"use strict";

const editor = document.getElementById("editor");
const contentField = document.getElementById("content");
const previewBox = document.getElementById("preview");
const previewButton = document.getElementById("preview-button");
const restoreBox = document.getElementById("restore");
const storageKey = `unsaved-post-${editor.dataset.post}`;
const savedFields = ["title", "content", "summary", "tags", "author_name", "slug", "cover_image"];
let saveTimer = 0;

/**
 * Collect the text fields of the editor.
 * @returns {Object<string, string>} The values by field name.
 */
function collectFields() {
  return Object.fromEntries(savedFields.map((name) => [name, editor.elements[name].value]));
}

/**
 * Keep the current text in this browser, in case the session ends.
 * @returns {void}
 */
function storeFields() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(collectFields()));
  } catch {
    // Storage is full or blocked. Saving to the blog still works.
  }
}

/**
 * Store the text shortly after the last key press.
 * @returns {void}
 */
function scheduleStore() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(storeFields, 500);
}

/**
 * Read text kept from an earlier edit.
 * @returns {Object<string, string>|null} The values, or null when there are none.
 */
function readStoredFields() {
  try {
    return JSON.parse(localStorage.getItem(storageKey));
  } catch {
    return null;
  }
}

/**
 * Forget the kept text.
 * @param {string} key The storage key to clear.
 * @returns {void}
 */
function forgetFields(key) {
  try {
    localStorage.removeItem(key);
  } catch {
    // Nothing was stored.
  }
}

/**
 * Put the kept text back into the form.
 * @returns {void}
 */
function restoreFields() {
  const stored = readStoredFields() || {};
  for (const name of savedFields) {
    if (typeof stored[name] === "string") {
      editor.elements[name].value = stored[name];
    }
  }
  restoreBox.hidden = true;
}

/**
 * Drop the kept text and hide the offer.
 * @returns {void}
 */
function discardFields() {
  forgetFields(storageKey);
  restoreBox.hidden = true;
}

/**
 * Offer to restore kept text when it differs from what is shown.
 * @returns {void}
 */
function offerRestore() {
  const stored = readStoredFields();
  if (stored && JSON.stringify(stored) !== JSON.stringify(collectFields())) {
    restoreBox.hidden = false;
  }
}

/**
 * Switch between writing and previewing.
 * @returns {Promise<void>} Resolves when the preview is shown or hidden.
 */
async function togglePreview() {
  if (!previewBox.hidden) {
    previewBox.hidden = true;
    contentField.hidden = false;
    previewButton.textContent = "Preview";
    previewButton.setAttribute("aria-pressed", "false");
    return;
  }
  previewButton.disabled = true;
  try {
    const body = new FormData();
    body.set("formToken", editor.elements.formToken.value);
    body.set("content", contentField.value);
    const response = await fetch("/admin/preview", { method: "POST", body, redirect: "error" });
    if (!response.ok) {
      throw new Error(`Status ${response.status}`);
    }
    previewBox.innerHTML = await response.text();
  } catch {
    previewBox.textContent = "The preview couldn't be loaded. Your session may have ended. Open the admin area in a new tab to sign in again; your text is kept here.";
  }
  previewButton.disabled = false;
  previewBox.hidden = false;
  contentField.hidden = true;
  previewButton.textContent = "Back to writing";
  previewButton.setAttribute("aria-pressed", "true");
}

if ("saved" in editor.dataset) {
  forgetFields(storageKey);
  forgetFields("unsaved-post-new");
}
offerRestore();
previewButton.hidden = false;
previewButton.addEventListener("click", togglePreview);
editor.addEventListener("input", scheduleStore);
editor.addEventListener("submit", storeFields);
restoreBox.querySelector("[data-restore]").addEventListener("click", restoreFields);
restoreBox.querySelector("[data-discard]").addEventListener("click", discardFields);
