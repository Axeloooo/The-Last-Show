import { useState } from "react";

// Must match MAX_IMAGE_BYTES in functions/create-obituary/main.py
const MAX_IMAGE_BYTES = 4 * 1024 * 1024;

function ObituaryCreator({ loading, changeVisibilityCreator, onAddObituary }) {
  const dt = new Date();
  dt.setMinutes(dt.getMinutes() - dt.getTimezoneOffset());
  const [name, setName] = useState("");
  const [birthDate, setBirthDate] = useState("");
  const [deathDate, setDeathDate] = useState("");
  const [img, setImg] = useState(null);
  const [accessCode, setAccessCode] = useState("");

  const onSubmit = (e) => {
    e.preventDefault();
    onAddObituary(img, name, birthDate, deathDate, accessCode);
  };

  const handleImageChange = (e) => {
    if (e.target.files.length > 0) {
      const file = e.target.files[0];
      if (file.size > MAX_IMAGE_BYTES) {
        alert("The image must be 4 MB or smaller.");
        e.target.value = "";
        setImg(null);
        return;
      }
      setImg(file);
    }
  };

  return (
    <div className="creator-display">
      <div
        className="obituary-creator-close-button"
        onClick={changeVisibilityCreator}
      >
        x
      </div>
      <form className="obituary-creator-container" onSubmit={onSubmit}>
        <h1 className="title">Create a New Obituary</h1>
        <label htmlFor="img-upload" className="img-upload-label">
          <input
            id="img-upload"
            type="file"
            accept="image/png,image/jpeg,image/gif,image/webp"
            required
            onChange={handleImageChange}
          />
          {img ? (
            <p>Select an image for the deceased ({img.name})</p>
          ) : (
            <p>Select an image for the deceased</p>
          )}
        </label>
        <input
          className="creator-name-input"
          type="text"
          placeholder="Name of the deceased"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <div className="creator-date-container">
          <p>Born: </p>
          <input
            className="date-input-birth"
            type="datetime-local"
            onChange={(e) => setBirthDate(e.target.value)}
            required
          />
          <p>Died: </p>
          <input
            className="date-input-death"
            type="datetime-local"
            onChange={(e) => setDeathDate(e.target.value)}
            required
          />
        </div>
        <input
          className="creator-name-input"
          type="password"
          placeholder="Access code"
          autoComplete="off"
          value={accessCode}
          onChange={(e) => setAccessCode(e.target.value)}
          required
        />
        {loading ? (
          <button
            disabled={true}
            type="submit"
            value="Submit"
            className="creator-submit-button-disabled"
          >
            Please wait. It's not like they-re gonna be late for something.
          </button>
        ) : (
          <button
            type="submit"
            value="Submit"
            className="creator-submit-button"
          >
            Write Obituary
          </button>
        )}
      </form>
    </div>
  );
}

export default ObituaryCreator;
