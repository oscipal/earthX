<#-- Copy of base/login/passkeys.ftl, Keycloak 26.8.3, sha256
     64acd32cc34fa1e4537912f0c54e1730bb8b7b29d04640804c8bf7a6029a2f01 (M6-34, docs/plans/m6/m6-34-csp-auth.md O2).
     Changed only where values stood in an inline script: the challenge of the request and the policy for the passkey
     on the login page; js/earthx-csp.js reads them from data- attributes. -->
<#macro conditionalUIData>
    <#if enableWebAuthnConditionalUI?has_content>
        <form id="webauth" action="${url.loginAction}" method="post" data-earthx-passkeys
              data-is-user-identified="${isUserIdentified}" data-challenge="${challenge}"
              data-user-verification="${userVerification}" data-rp-id="${rpId}" data-create-timeout="${createTimeout?c}"
              data-mediation="${mediation!'conditional'}" data-authenticator-attachment="${authenticatorAttachment}"
              data-passkey-errmsg="${msg("passkey-unsupported-browser-text")}"
              data-webauthn-errmsg="${msg("webauthn-unsupported-browser-text")}">
            <input type="hidden" id="clientDataJSON" name="clientDataJSON"/>
            <input type="hidden" id="authenticatorData" name="authenticatorData"/>
            <input type="hidden" id="signature" name="signature"/>
            <input type="hidden" id="credentialId" name="credentialId"/>
            <input type="hidden" id="userHandle" name="userHandle"/>
            <input type="hidden" id="error" name="error"/>
        </form>
        <#if authenticators??>
            <form id="authn_select" class="${properties.kcFormClass!}">
                <#list authenticators.authenticators as authenticator>
                    <input type="hidden" name="authn_use_chk" value="${authenticator.credentialId}"/>
                </#list>
            </form>
        </#if>
        <a id="authenticateWebAuthnButton" href="#" class="${properties.kcButtonSecondaryClass!} ${properties.kcButtonBlockClass!} ${properties.kcMarginTopClass!}">
            ${msg("webauthn-doAuthenticate")}
        </a>
    </#if>
</#macro>
