# add your create-obituary function here

import datetime
import uuid
import boto3
import json
import base64
import hashlib
import hmac
import os
import time
import requests
from requests_toolbelt.multipart import decoder


# Create the clients
ssm = boto3.client("ssm", "ca-central-1")
polly = boto3.client("polly", "ca-central-1")

# Create the resource of dynamodb
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("the-last-show-30145429")

# Create the credentials dictionary
credentials = {}

# The only SSM parameters this function reads. The IAM role is scoped to
# exactly these names (see ssm_parameter_names in infra/main.tf).
SSM_PARAMETER_NAMES = [
    "OpenAI_API_Key",
    "Cloudinary_API_Key",
    "Cloudinary_API_Secret",
    "Cloudinary_Cloud_Name",
]

# Upload limits. A Lambda Function URL request is capped at 6 MB, and the
# body is base64 encoded, so the image has to be well under that anyway.
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_NAME_LENGTH = 100
MAX_DATE_LENGTH = 32

# Magic bytes for the image formats we accept
IMAGE_SIGNATURES = {
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/gif": [b"GIF87a", b"GIF89a"],
}


class ValidationError(Exception):
    """Raised when the request is rejected before any paid API is called"""

    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def error_response(status_code, message):
    """
    Build an error response

    :param status_code: The HTTP status code
    :param message: The error message
    :return: The response
    """

    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps({
            "error": message
        })
    }


def check_access_code(headers):
    """
    Reject the request unless it carries the shared access code

    :param headers: The request headers (lowercased by Lambda Function URLs)
    """

    expected = os.environ.get("CREATE_ACCESS_CODE", "")
    provided = headers.get("x-access-code", "")

    # Fail closed if the access code is not configured
    if not expected or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise ValidationError(401, "Invalid or missing access code")


def get_form_fields(data):
    """
    Map the multipart parts by their form field name

    :param data: The decoded multipart data
    :return: A dictionary of field name to (content type, content)
    """

    fields = {}
    for part in data.parts:
        disposition = part.headers.get(b"Content-Disposition", b"").decode()
        for item in disposition.split(";"):
            key, _, value = item.strip().partition("=")
            if key == "name":
                content_type = part.headers.get(b"Content-Type", b"").decode()
                fields[value.strip('"')] = (content_type.lower(), part.content)
    return fields


def validate_image(content_type, content):
    """
    Check the image size, declared content type and actual file signature

    :param content_type: The content type declared by the client
    :param content: The image bytes
    """

    if not content:
        raise ValidationError(400, "An image is required")

    if len(content) > MAX_IMAGE_BYTES:
        raise ValidationError(413, "The image must be 4 MB or smaller")

    signatures = IMAGE_SIGNATURES.get(content_type)
    if content_type == "image/webp":
        valid = content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    else:
        valid = bool(signatures) and any(
            content.startswith(s) for s in signatures)

    if not valid:
        raise ValidationError(
            415, "The image must be a PNG, JPEG, GIF or WebP file")


def validate_text(fields, field, max_length):
    """
    Get a required text field and check its length

    :param fields: The form fields
    :param field: The field name
    :param max_length: The maximum length
    :return: The decoded text
    """

    if field not in fields:
        raise ValidationError(400, f"Missing field: {field}")

    try:
        value = fields[field][1].decode().strip()
    except UnicodeDecodeError:
        raise ValidationError(400, f"Invalid field: {field}")

    if not value or len(value) > max_length:
        raise ValidationError(
            400, f"{field} must be between 1 and {max_length} characters")

    return value


def get_parameters():
    """
    Get the named parameters this function needs from SSM

    :return: The parameters
    """

    # Fetch only the parameters this function uses
    response = ssm.get_parameters(
        Names=SSM_PARAMETER_NAMES, WithDecryption=True)

    if response.get("InvalidParameters"):
        raise Exception(
            f"Missing SSM parameters: {response['InvalidParameters']}")

    # Return the request payload with the parameters
    return response


def set_credentials(parameters):
    """
    Set the credentials

    :param parameters: The parameters
    :return: The credentials
    """

    try:
        # Set the credentials from SSM
        for parameter in parameters['Parameters']:
            credentials[parameter["Name"]] = parameter['Value']

        # Return the credentials
        return credentials

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def create_query_string(body):
    """
    Create the query string

    :param dictionary: The body
    :return: The query string
    """

    try:
        # Create the query string
        query_string = ""

        # Loop through the body and create the query string
        for idx, (k, v) in enumerate(body.items()):
            query_string = f"{k}={v}" if idx == 0 else f"{query_string}&{k}={v}"

        # Return the query string
        return query_string

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def sort_dictionary(dictionary, exclude):
    """
    Sort the dictionary

    :param dictionary: The dictionary
    :param exclude: The keys to exclude
    :return: The sorted dictionary
    """

    try:
        # Return the sorted dictionary
        return {k: v for k, v in sorted(dictionary.items(), key=lambda item: item[0]) if k not in exclude}

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def create_signature(body):
    """
    Create the signature

    :param body: The body
    :return: The signature
    """

    try:
        # Create the signature
        exclude = ["api_key", "resource_type", "cloud_name"]
        sorted_body = sort_dictionary(body, exclude)
        query_string = create_query_string(sorted_body)

        # Create the query string
        query_string_appended = f"{query_string}{credentials['Cloudinary_API_Secret']}"

        signature = hashlib.sha1(query_string_appended.encode()).hexdigest()
        return signature

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def upload_to_cloudinary(filename, resource_type):
    """
    Upload the obituary image or audio to Cloudinary

    :param filename: The filename
    :param resource_type: The resource type
    :return: The url
    """

    try:
        # Set the body
        body = {
            "api_key": credentials["Cloudinary_API_Key"],
        }

        # Set the files
        files = {
            "file": open(filename, "rb"),
        }

        # Set the timestamp
        timestamp = int(time.time())
        body["timestamp"] = timestamp

        # Add the eager transformation if the resource type is an image
        if resource_type == "image":
            body["eager"] = "e_art:zorro"

        # Create the signature
        body["signature"] = create_signature(body)

        # Http post request to Cloudinary
        url = f"https://api.cloudinary.com/v1_1/{credentials['Cloudinary_Cloud_Name']}/{resource_type}/upload"

        res = requests.post(url, data=body, files=files)

        if resource_type == "image":
            return res.json()["eager"][0]["url"]

        return res.json()["url"]

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def create_obituary_with_chatgpt(prompt):
    """
    Create an obituary with OpenAI's GPT-3 API

    :param prompt: The prompt
    :return: The obituary text
    """

    try:
        # Set the url, headers and body
        url = f"https://api.openai.com/v1/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {credentials['OpenAI_API_Key']}"
        }
        body = {
            "model": "text-curie-001",
            "prompt": prompt,
            "max_tokens": 600,
            "temperature": 0.2,
        }

        # Http post request to OpenAI's GPT-3 API
        response = requests.post(url, headers=headers, json=body)
        data = response.json()

        # Return the obituary text
        return data['choices'][0]['text']

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def create_obituary_with_polly(text):
    """
    Create an obituary mp3 with Amazon Polly

    :param text: The obituary text
    :return: The obituary audio mp3
    """

    try:
        # Method from polly client to synthesize speech
        response = polly.synthesize_speech(
            Engine="standard",
            LanguageCode="en-US",
            Text=text,
            TextType="text",
            OutputFormat="mp3",
            VoiceId="Joanna"
        )

        # Write the audio stream to a file
        filename = "/tmp/obituary.mp3"
        with open(filename, "wb") as f:
            f.write(response['AudioStream'].read())

        # Return the audio stream
        return filename

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def put_item_to_dynamodb(item):
    """
    Put an item to DynamoDB

    :param item: The item
    :return: The response
    """

    try:
        # Put an item to DynamoDB
        res = table.put_item(Item=item)

        # Return the response
        return res

    except Exception as e:
        # Print the error
        print(e)

        # Return the error
        return {
            "statusCode": 500,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps({
                "Error": str(e)
            })
        }


def lambda_handler(event, context):
    """
    Lambda handler

    :param event: event
    :param context: context
    :return: obituary with image url, audio url and obituary text
    """

    try:

        headers = event.get("headers") or {}

        # Reject callers without the access code before doing any work
        check_access_code(headers)

        # Get the body
        body = event.get("body") or ""

        # Decode the body if it is base64 encoded
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body)

        # Decode the body
        content_type = headers.get("content-type", "")
        if not content_type.startswith("multipart/form-data"):
            raise ValidationError(400, "Expected multipart/form-data")

        try:
            data = decoder.MultipartDecoder(body, content_type)
        except Exception:
            raise ValidationError(400, "Invalid multipart body")

        # Validate the form fields before calling any paid API
        fields = get_form_fields(data)
        if "image" not in fields:
            raise ValidationError(400, "An image is required")
        image_type, image = fields["image"]
        validate_image(image_type, image)
        name = validate_text(fields, "name", MAX_NAME_LENGTH)
        born_year = validate_text(fields, "birthDate", MAX_DATE_LENGTH)
        died_year = validate_text(fields, "deathDate", MAX_DATE_LENGTH)

        # Write the image to a file
        filename = "/tmp/obituary.png"
        with open(filename, "wb") as f:
            f.write(image)

        # Get the SSM parameters once per container
        if not credentials:
            parameters = get_parameters()

            # Set the credentials from SSM
            _ = set_credentials(parameters)

        # Create the prompt
        prompt = f"Write an obituary about a fictional character named {name} who was born on {born_year} and died on {died_year}."

        # Create the obituary with OpenAI's GPT-3 API
        obituary_text = create_obituary_with_chatgpt(prompt)

        # Create the obituary audio with Amazon Polly
        obituary_audio = create_obituary_with_polly(obituary_text)

        # Upload the obituary image to Cloudinary
        obituary_image_url = upload_to_cloudinary(filename, "image")

        # Upload the obituary audio to Cloudinary
        obituary_audio_url = upload_to_cloudinary(obituary_audio, "video")

        # Generate a random id
        id = str(uuid.uuid4())
        timestamp = str(datetime.datetime.now())

        # Create item for DynamoDB
        item = {
            "id": id,
            "name": name,
            "born_year": born_year,
            "died_year": died_year,
            "obituary_image_url": obituary_image_url,
            "obituary_audio_url": obituary_audio_url,
            "obituary_text": obituary_text,
            "created_at": timestamp
        }

        # Put the item to DynamoDB
        _ = put_item_to_dynamodb(item)

        # Return a status code 200 if everything is OK
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json"
            },
            "body": json.dumps(item)
        }

    except ValidationError as e:
        # Return the client error without calling any paid API
        return error_response(e.status_code, e.message)

    except Exception as e:
        # Print the error in CloudWatch
        print(e)

        # Return a generic status code 500 without internal details
        return error_response(500, "Internal server error")
