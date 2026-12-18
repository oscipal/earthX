<#-- Copy of keycloak.v2/login/webauthn-register.ftl, Keycloak 26.8.3, sha256
     6d14779fc5fedec2e22032520edc4df0f3b566fc17bea38acdd113c456ea5e26 (M6-34, docs/plans/m6/m6-34-csp-auth.md O4).
     Changed only where values stood in an inline script: the challenge, the user and the policy of the registration;
     js/earthx-csp.js reads them from data- attributes. -->
<#import "template.ftl" as layout>
<#import "password-commons.ftl" as passwordCommons>
<#import "buttons.ftl" as buttons>

<@layout.registrationLayout; section>
    <#if section = "title">
        title
    <#elseif section = "header">
        ${msg("webauthn-registration-title")}
    <#elseif section = "form">
    <div class="${properties.kcFormClass!}">
        <form id="register" action="${url.loginAction}" method="post" data-earthx-webauthn-register
              data-challenge="${challenge}" data-userid="${userid}" data-username="${username}"
              data-signature-algorithms="<#list signatureAlgorithms as sigAlg>${sigAlg?c}<#sep>,</#list>"
              data-rp-entity-name="${rpEntityName}" data-rp-id="${rpId}"
              data-attestation-conveyance-preference="${attestationConveyancePreference}"
              data-authenticator-attachment="${authenticatorAttachment}" data-require-resident-key="${requireResidentKey}"
              data-resident-key="${residentKey}" data-user-verification-requirement="${userVerificationRequirement}"
              data-create-timeout="${createTimeout?c}" data-exclude-credential-ids="${excludeCredentialIds}"
              data-init-label="${msg("webauthn-registration-init-label")}"
              data-init-label-prompt="${msg("webauthn-registration-init-label-prompt")}"
              data-errmsg="${msg("webauthn-unsupported-browser-text")}">
            <div class="${properties.kcFormGroupClass!}">
                <input type="hidden" id="clientDataJSON" name="clientDataJSON"/>
                <input type="hidden" id="attestationObject" name="attestationObject"/>
                <input type="hidden" id="publicKeyCredentialId" name="publicKeyCredentialId"/>
                <input type="hidden" id="authenticatorLabel" name="authenticatorLabel"/>
                <input type="hidden" id="transports" name="transports"/>
                <input type="hidden" id="authenticatorAttachment" name="authenticatorAttachment"/>
                <input type="hidden" id="error" name="error"/>
                <@passwordCommons.logoutOtherSessions/>
            </div>
        </form>

            <@buttons.actionGroup horizontal=true>
                <@buttons.button id="registerWebAuthn" label="doRegisterSecurityKey"/>
                <#if !isSetRetry?has_content && isAppInitiatedAction?has_content>
                    <form class="${properties.kcFormClass!}" action="${url.loginAction}"
                          id="kc-webauthn-settings-form" method="post">
                        <@buttons.button id="cancelWebAuthnAIA" name="cancel-aia" label="doCancel" type="secondary"/>
                    </form>
                </#if>
            </@buttons.actionGroup>
    </div>
    </#if>
</@layout.registrationLayout>
