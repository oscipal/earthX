// A second email field on the pages for registration and for changing the address (plan M6-17a §3.6, Otto
// 05.12.2026). It guards against typos only; the password and the confirmation mail carry the security. The field
// has no name, so the browser never sends it and Keycloak never sees it. On changing the address Keycloak fills the
// field with the current address; it is emptied and called "New email" (probe 5, B5), unless Keycloak sent the page
// back with an error for the address typed.
(function () {
  'use strict';

  var MESSAGE = 'Email addresses do not match';
  var LABELS = {
    'kc-register-form': [null, 'Confirm email'],
    'kc-update-email-form': ['New email', 'Confirm new email']
  };
  var FORMS = Object.keys(LABELS);

  function normal(value) {
    return value.trim().toLowerCase();
  }

  function setUp() {
    var form = null;
    for (var i = 0; i < FORMS.length && !form; i++) {
      form = document.getElementById(FORMS[i]);
    }
    var email = form && form.querySelector('input#email');
    if (!email || email.disabled || email.readOnly || email.type === 'hidden') {
      return;
    }
    var group = email.closest('.pf-v5-c-form__group');
    if (!group || document.getElementById('email-confirm')) {
      return;
    }

    var copy = group.cloneNode(true);
    var nodes = copy.querySelectorAll('[id^="form-help-text-"]');
    for (var j = 0; j < nodes.length; j++) {
      nodes[j].remove();
    }
    var label = copy.querySelector('label[for="email"]');
    label.setAttribute('for', 'email-confirm');
    var labels = LABELS[form.id];
    copy.querySelector('.pf-v5-c-form__label-text').textContent = labels[1];
    if (labels[0]) {
      group.querySelector('.pf-v5-c-form__label-text').textContent = labels[0];
      if (!document.getElementById('input-error-email')) {
        email.value = '';
      }
    }
    var errors = copy.querySelector('#input-error-container-email');
    errors.id = 'input-error-container-email-confirm';
    errors.textContent = '';

    var confirm = copy.querySelector('input#email');
    var attributes = Array.prototype.slice.call(confirm.attributes);
    for (var k = 0; k < attributes.length; k++) {
      if (['class', 'type', 'maxlength'].indexOf(attributes[k].name) < 0) {
        confirm.removeAttribute(attributes[k].name);
      }
    }
    confirm.id = 'email-confirm';
    confirm.value = '';
    confirm.setAttribute('autocomplete', 'off');
    confirm.setAttribute('aria-invalid', 'false');
    var wrapper = confirm.parentNode;
    wrapper.classList.remove('pf-m-error');
    var icons = wrapper.querySelectorAll('.pf-v5-c-form-control__utilities');
    for (var m = 0; m < icons.length; m++) {
      icons[m].remove();
    }
    group.parentNode.insertBefore(copy, group.nextSibling);

    function clear() {
      errors.textContent = '';
      wrapper.classList.remove('pf-m-error');
      confirm.setAttribute('aria-invalid', 'false');
      confirm.removeAttribute('aria-describedby');
    }

    function show() {
      clear();
      var outer = document.createElement('div');
      outer.className = 'pf-v5-c-form__helper-text';
      outer.setAttribute('aria-live', 'polite');
      var inner = document.createElement('div');
      inner.className = 'pf-v5-c-helper-text';
      var item = document.createElement('div');
      item.className = 'pf-v5-c-helper-text__item pf-m-error';
      item.id = 'input-error-email-confirm';
      var text = document.createElement('span');
      text.className = 'pf-v5-c-helper-text__item-text pf-m-error kc-feedback-text';
      text.textContent = MESSAGE;
      item.appendChild(text);
      inner.appendChild(item);
      outer.appendChild(inner);
      errors.appendChild(outer);
      wrapper.classList.add('pf-m-error');
      confirm.setAttribute('aria-invalid', 'true');
      confirm.setAttribute('aria-describedby', item.id);
    }

    email.addEventListener('input', clear);
    confirm.addEventListener('input', clear);
    form.addEventListener('submit', function (event) {
      if (event.submitter && event.submitter.name === 'cancel-aia') {
        return;
      }
      if (normal(email.value) !== normal(confirm.value)) {
        event.preventDefault();
        event.stopImmediatePropagation();
        show();
        confirm.focus();
      }
    }, true);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setUp);
  } else {
    setUp();
  }
})();
