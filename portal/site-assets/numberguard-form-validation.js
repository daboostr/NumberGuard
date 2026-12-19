(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root && root.document) {
    if (root.document.readyState === "complete") api.install(root);
    else root.addEventListener("load", function () { api.install(root); }, { once: true });
  }
}(typeof window === "undefined" ? null : window, function () {
  "use strict";

  function validText(value, required, maxLength) {
    if (typeof value !== "string") return false;
    var trimmed = value.trim();
    return (!required || trimmed.length > 0) && trimmed.length <= maxLength &&
      !/[\u0000-\u001f\u007f]/.test(value);
  }

  function validPhone(value) {
    if (typeof value !== "string") return false;
    if (/[\u0000-\u001f\u007f]/.test(value)) return false;
    var trimmed = value.trim();
    if (!/^\+?[0-9][0-9 ()-]*$/.test(trimmed)) return false;
    var digits = trimmed.replace(/[^0-9]/g, "");
    return digits.length >= 10 && digits.length <= 15;
  }

  function install(win) {
    var doc = win.document;
    var container = doc.getElementById("ng-number-form");
    if (!container || container.dataset.ngValidatorsInstalled === "true") return;
    var label = doc.getElementById(container.dataset.labelId);
    var phone = doc.getElementById(container.dataset.phoneId);
    var device = doc.getElementById(container.dataset.deviceId);
    var warning = doc.getElementById("ng-validation-warning");
    if (!label || !phone || !device || !Array.isArray(win.Page_Validators)) {
      if (warning) warning.hidden = false;
      if (win.console) win.console.error("NumberGuard form validation could not be initialized; verify the basic form field IDs and validators.");
      return;
    }

    function addValidator(id, field, message, validate) {
      var validator = doc.createElement("span");
      validator.id = id;
      validator.style.display = "none";
      validator.controltovalidate = field.id;
      validator.errormessage = message;
      validator.validationGroup = "";
      validator.initialvalue = "";
      validator.evaluationfunction = function () { return validate(field.value); };
      win.Page_Validators.push(validator);
    }

    addValidator("ng-label-validator", label, "Enter a label of 1 to 60 characters.", function (value) { return validText(value, true, 60); });
    addValidator("ng-phone-validator", phone, "Enter a phone number containing 10 to 15 digits.", validPhone);
    addValidator("ng-device-validator", device, "Enter a device description of at most 100 characters.", function (value) { return validText(value, false, 100); });
    container.dataset.ngValidatorsInstalled = "true";
  }

  return { validText: validText, validPhone: validPhone, install: install };
}));
