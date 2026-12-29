"use strict";

/**
 * Read the saved color theme.
 * @returns {string} "light", "dark", or an empty string when nothing is saved.
 */
function readSavedTheme() {
  try {
    return localStorage.getItem("theme") || "";
  } catch {
    return "";
  }
}

/**
 * Tell whether the page is dark right now.
 * @returns {boolean} True for the dark theme, chosen or from the system.
 */
function isDarkNow() {
  const chosen = document.documentElement.dataset.theme;
  return chosen ? chosen === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
}

/**
 * Switch to the other theme and remember the choice.
 * @returns {void}
 */
function switchTheme() {
  const theme = isDarkNow() ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("theme", theme);
  } catch {
    // The choice then lasts only for this page.
  }
}

/**
 * Show the theme button, which needs JavaScript to work.
 * @returns {void}
 */
function connectThemeButton() {
  const button = document.querySelector("[data-theme-button]");
  if (button) {
    button.hidden = false;
    button.addEventListener("click", switchTheme);
  }
}

const savedTheme = readSavedTheme();
if (savedTheme) {
  document.documentElement.dataset.theme = savedTheme;
}
document.addEventListener("DOMContentLoaded", connectThemeButton);
