"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assets = path.join(__dirname, "site-assets");
const validation = require(path.join(assets, "numberguard-form-validation.js"));
const read = (file) => fs.readFileSync(path.join(assets, file), "utf8");

for (const [value, expected] of [
  ["+1 (202) 555-0123", true], ["202-555-0123", true],
  ["1234567890", true], ["+123456789012345", true],
  [" 202 555 0123 ", true], ["123456789", false],
  ["1234567890123456", false], ["+ 12025550123", false],
  ["202.555.0123", false], ["2025550123 ext 4", false],
  ["++12025550123", false], ["<script>2025550123</script>", false],
  ["2025550123\n", false], ["202\n5550123", false],
  ["", false], [null, false],
]) {
  test(`phone validation ${JSON.stringify(value)}`, () => assert.equal(validation.validPhone(value), expected));
}

for (const [value, required, max, expected] of [
  ["Home", true, 60, true], ["   ", true, 60, false],
  ["", false, 100, true], ["a".repeat(60), true, 60, true],
  ["a".repeat(61), true, 60, false], ["a".repeat(100), false, 100, true],
  ["a".repeat(101), false, 100, false], ["device\tname", false, 100, false],
  ["name\u0000", true, 60, false], [null, false, 100, false],
  ["<img src=x onerror=alert(1)>", true, 60, true],
]) {
  test(`text validation ${JSON.stringify(value)} required=${required}`, () => assert.equal(validation.validText(value, required, max), expected));
}

function fakeWindow(missing = "") {
  const elements = {
    "ng-number-form": { dataset: { labelId: "label", phoneId: "phone", deviceId: "device" } },
    "ng-validation-warning": { hidden: true },
    label: { id: "label", value: "Home" },
    phone: { id: "phone", value: "2025550123" },
    device: { id: "device", value: "Demo" },
  };
  if (missing) delete elements[missing];
  const errors = [];
  const win = {
    document: {
      getElementById: (id) => elements[id] || null,
      createElement: () => ({ style: {} }),
    },
    Page_Validators: [],
    console: { error: (message) => errors.push(message) },
  };
  return { win, elements, errors };
}

test("native form installs exactly three validators and checks current field values", () => {
  const { win, elements } = fakeWindow();
  validation.install(win);
  validation.install(win);
  assert.equal(win.Page_Validators.length, 3);
  assert.ok(win.Page_Validators.every((v) => v.evaluationfunction()));
  elements.label.value = " ";
  elements.phone.value = "123";
  elements.device.value = "a".repeat(101);
  assert.ok(win.Page_Validators.every((v) => !v.evaluationfunction()));
  assert.deepEqual(win.Page_Validators.map((v) => v.controltovalidate), ["label", "phone", "device"]);
});

test("missing form field surfaces an error instead of silently installing partial checks", () => {
  const { win, elements, errors } = fakeWindow("phone");
  validation.install(win);
  assert.equal(elements["ng-validation-warning"].hidden, false);
  assert.equal(win.Page_Validators.length, 0);
  assert.equal(errors.length, 1);
});

test("missing platform validators surfaces an error", () => {
  const { win, elements, errors } = fakeWindow();
  delete win.Page_Validators;
  validation.install(win);
  assert.equal(elements["ng-validation-warning"].hidden, false);
  assert.equal(errors.length, 1);
});

test("all customer values rendered in the dashboard are escaped for HTML", () => {
  const dashboard = read("dashboard.html");
  const outputs = [...dashboard.matchAll(/{{\s*(number\.[^}]+)\s*}}/g)].map((m) => m[1].trim());
  assert.equal(outputs.length, 3);
  for (const expression of outputs) assert.match(expression, /\|\s*escape\s*$/);
  assert.match(dashboard, /value="{{\s*user\.id\s*\|\s*escape\s*}}"/);
  assert.doesNotMatch(read("numberguard-form-validation.js"), /innerHTML|outerHTML|insertAdjacentHTML|document\.write/);
});

test("data query uses the selected schema and is authenticated and contact-filtered", () => {
  const dashboard = read("dashboard.html");
  assert.match(dashboard, /if user[\s\S]*fetchxml ng_numbers/);
  assert.match(dashboard, /entity name="ng_registeredphone"/);
  assert.match(dashboard, /condition attribute="ng_contact" operator="eq" value="{{ user\.id \| escape }}"/);
  for (const column of ["ng_name", "ng_phonenumber", "ng_device"]) {
    assert.ok(dashboard.includes(`<attribute name="${column}"></attribute>`));
  }
  assert.doesNotMatch(dashboard, /link-entity|authenticationprofile|ng_voicecontact/i);
});

test("all numbers remain pending and enrollment unknown regardless of stored status", () => {
  const dashboard = read("dashboard.html");
  assert.match(dashboard, /<span class="ng-status">Pending verification<\/span>/);
  assert.match(dashboard, /<span class="ng-status">Unknown \/ Not verified<\/span>/);
  assert.doesNotMatch(dashboard, /ng_enrollmentstatus|ng_evidencecheckedon|ng-status--verified/);
});

test("creation uses the exact native authenticated form and control IDs", () => {
  const form = read("add-number.html");
  assert.match(form, /if user[\s\S]*entityform name: 'NumberGuard Add Phone'/);
  assert.match(form, /data-label-id="ng_name" data-phone-id="ng_phonenumber" data-device-id="ng_device"/);
  assert.doesNotMatch(form, /<form|contactid|_api\//i);
  assert.doesNotMatch(read("numberguard-form-validation.js"), /fetch\(|XMLHttpRequest|ajax\(/i);
});

test("native form custom JavaScript installs validators when the platform page loads", () => {
  const { win, elements } = fakeWindow();
  let onLoad;
  win.document.readyState = "loading";
  win.addEventListener = (event, handler) => {
    assert.equal(event, "load");
    onLoad = handler;
  };
  vm.runInNewContext(read("numberguard-form-validation.js"), { window: win });
  assert.equal(win.Page_Validators.length, 0);
  onLoad();
  assert.equal(win.Page_Validators.length, 3);
  elements.phone.value = "+12025550101";
  assert.ok(win.Page_Validators.every((v) => v.evaluationfunction()));
  elements.phone.value = "not a number";
  assert.equal(win.Page_Validators[1].evaluationfunction(), false);
});

test("add page gives the real demo fixture and uses only the native form custom JavaScript source", () => {
  const form = read("add-number.html");
  assert.match(form, /\+12025550101/);
  assert.match(form, /\+12025550100–\+12025550199/);
  assert.match(form, /fixture number may not be callable/i);
  assert.doesNotMatch(form, /<script\b/i);
  assert.match(read("INTEGRATION.md"), /\*\*Custom JavaScript\*\* field of the `NumberGuard Add Phone` basic form/);
});

test("integration notes report identity gates without claiming customer sign-in", () => {
  const doc = read("INTEGRATION.md");
  assert.match(doc, /anonymous requests[\s\S]*redirect to sign-in/i);
  assert.match(doc, /external callback returns\s+HTTP 500/);
  assert.match(doc, /customer session has not been demonstrated/i);
  assert.match(doc, /CAPTCHA must be completed normally/i);
});

test("integration identifies enhanced-model startup script metadata and unproven isolation", () => {
  const doc = read("INTEGRATION.md");
  assert.match(doc, /`registerstartupscript`/);
  assert.match(doc, /`mspp_registerstartupscript` Memo/);
  assert.match(doc, /`mspp_customjavascript` is not a valid field/);
  assert.match(doc, /anonymous redirect alone does not establish\s+contact-scoped data isolation/i);
});

test("customer journey and call-from-number instructions appear in all relevant pages", () => {
  const home = read("home.html");
  for (const step of ["Register", "Add Phone Number", "Call to request voice enrollment"]) assert.ok(home.includes(step));
  for (const file of ["home.html", "dashboard.html", "add-number.html", "instructions.html"]) {
    const body = read(file);
    assert.match(body, /1-833-269-4190/);
    assert.match(body, /from (the number you added|that number)/i);
    assert.match(body, /demonstration/i);
    assert.match(body, /routing for additional numbers is not yet verified/i);
    assert.match(body, /not protected and their devices are not enrolled/i);
    assert.match(body, /enrollment may not succeed on the first call/i);
  }
});

test("pagination is stable, bounded, and does not render raw request text", () => {
  const dashboard = read("dashboard.html");
  assert.match(dashboard, /request\.params\['ng_page'\][^%]*\|\s*plus: 0/);
  assert.match(dashboard, /ng_page < 1/);
  assert.match(dashboard, /ng_page > 1000/);
  assert.match(dashboard, /order attribute="ng_registeredphoneid"/);
  assert.doesNotMatch(dashboard, /{{\s*request\./);
});

test("routes are integrated and no schema placeholders remain", () => {
  const home = read("home.html"), dashboard = read("dashboard.html");
  assert.match(home, /href="\/my-numbers\/"/);
  assert.match(dashboard, /href="\/add-phone\/"/);
  for (const file of ["home.html", "dashboard.html", "add-number.html", "instructions.html"]) {
    assert.doesNotMatch(read(file), /ng_contract_|numberguard-dashboard|numberguard-add-number/);
  }
  assert.match(dashboard, /Device \(provided by you\)/);
});

test("responsive and keyboard-visible styles are provided", () => {
  const css = read("numberguard.css");
  assert.match(css, /@media\s*\(max-width:\s*700px\)/);
  assert.match(css, /:focus-visible/);
  assert.match(css, /\.ng-table-wrap\s*{[^}]*overflow-x:\s*auto/);
});

test("assets do not claim a site setting activation flag", () => {
  for (const file of ["home.html", "dashboard.html", "add-number.html", "instructions.html"]) {
    assert.doesNotMatch(read(file), /settings\[|ng_numbers_ready|ng_form_ready|ng_evidence_ready/);
  }
  assert.match(read("INTEGRATION.md"), /assets read no Power Pages site-setting activation\s+flags/);
});
