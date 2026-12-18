<#-- Copy of keycloak.v2/login/password-validation.ftl, Keycloak 26.8.3, sha256
     a7a7714a846e89d205f82e0cf1987c998f9e67988879906cb7ff90234db2aef1 (M6-34, docs/plans/m6/m6-34-csp-auth.md O3).
     Changed only where values stood in an inline script: the rules of the password policy and their messages;
     js/earthx-csp.js reads them from data- attributes. -->
<#macro templates>
    <template id="errorTemplate">
        <div class="${properties.kcFormHelperTextClass}" aria-live="polite">
            <div class="${properties.kcInputHelperTextClass}">
                <div class="${properties.kcInputHelperTextItemClass} ${properties.kcError}">
                    <ul class="${properties.kcInputErrorMessageClass}">
                    </ul>
                </div>
            </div>
        </div>
    </template>
    <template id="errorItemTemplate">
        <li></li>
    </template>
</#macro>

<#macro script field="">
    <template id="earthx-password-policy" data-field="${field}"
        data-length="${(passwordPolicies.length!-1)?c}" data-length-error="${msg('invalidPasswordMinLengthMessage')}"
        data-max-length="${(passwordPolicies.maxLength!-1)?c}" data-max-length-error="${msg('invalidPasswordMaxLengthMessage')}"
        data-lower-case="${(passwordPolicies.lowerCase!-1)?c}" data-lower-case-error="${msg('invalidPasswordMinLowerCaseCharsMessage')}"
        data-upper-case="${(passwordPolicies.upperCase!-1)?c}" data-upper-case-error="${msg('invalidPasswordMinUpperCaseCharsMessage')}"
        data-digits="${(passwordPolicies.digits!-1)?c}" data-digits-error="${msg('invalidPasswordMinDigitsMessage')}"
        data-special-chars="${(passwordPolicies.specialChars!-1)?c}" data-special-chars-error="${msg('invalidPasswordMinSpecialCharsMessage')}"></template>
</#macro>
