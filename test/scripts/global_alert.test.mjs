import assert from "node:assert/strict";
import { test } from "node:test";

import { initGlobalAlertDismissal } from "../../src/scripts/global-alert.js";

const serialiseCookie = (ids) =>
  `dismissed_notifications=${encodeURIComponent(JSON.stringify(ids))}`;

const readWrittenCookie = (writtenCookie, canWrite) => {
  if (canWrite && writtenCookie) {
    const [, value] = writtenCookie;
    return value;
  }
  return null;
};

const setup = (cookie, settings = true, canWrite = true) => {
  let click = null;
  let changePreference = null;
  let removed = false;
  let writtenCookie = null;
  let settingsEnabled = settings;
  const button = {
    hidden: true,
    value: "456",
    addEventListener(event, callback) {
      assert.equal(event, "click");
      click = callback;
    },
    closest() {
      return { remove: () => (removed = true) };
    },
  };
  const cookies = {
    preference: () => settingsEnabled,
    on(event, callback) {
      assert.equal(event, "changePreference");
      changePreference = callback;
    },
    set(...args) {
      writtenCookie = args;
    },
    get: () => readWrittenCookie(writtenCookie, canWrite),
  };
  globalThis.document = {
    cookie,
    querySelector: () => button,
  };
  initGlobalAlertDismissal(cookies);
  return {
    button,
    click: () => click(),
    changeSettings(value) {
      settingsEnabled = value;
      changePreference({ settings: value });
    },
    get removed() {
      return removed;
    },
    get writtenCookie() {
      return writtenCookie;
    },
  };
};

test("dismissal merges existing cookies and writes catalogue-compatible IDs", () => {
  const state = setup(
    `${serialiseCookie(["123"])}; ${serialiseCookie(JSON.parse("[789]"))}`,
  );
  assert.equal(state.button.hidden, false);
  state.click();
  assert.equal(state.removed, true);
  assert.deepEqual(state.writtenCookie, [
    "dismissed_notifications",
    "[123,789,456]",
    { session: true },
  ]);
  assert.equal(
    document.cookie,
    "dismissed_notifications=; Path=/; Max-Age=0; SameSite=Lax",
  );
});

test("dismissal requires settings cookie consent", () => {
  const state = setup("", false);
  assert.equal(state.button.hidden, true);
  state.click();
  assert.equal(state.writtenCookie, null);
  assert.equal(state.removed, false);

  state.changeSettings(true);
  assert.equal(state.button.hidden, false);
  state.click();
  assert.deepEqual(state.writtenCookie, [
    "dismissed_notifications",
    "[456]",
    { session: true },
  ]);
});

test("failed cookie writes keep the alert and restore previous dismissals", (context) => {
  const error = context.mock.method(console, "error", () => null);
  const state = setup(serialiseCookie(JSON.parse("[123]")), true, false);

  state.click();

  assert.equal(state.removed, false);
  assert.ok(error.mock.callCount());
  assert.equal(
    document.cookie,
    `${serialiseCookie(JSON.parse("[123]"))}; Path=/; SameSite=Lax`,
  );
});
