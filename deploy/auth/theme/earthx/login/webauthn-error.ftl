<#-- Copy of keycloak.v2/login/webauthn-error.ftl, Keycloak 26.8.3, sha256
     9a67cf7ee269b6a5dbdd7eb9ffca1247204b885938ec8dde10a4e980c0e6cfa5 (M6-34, docs/plans/m6/m6-34-csp-auth.md O6).
     Changed only where values stood in an inline script: the execution to retry, and its handler on "Try again";
     js/earthx-csp.js reads them from data- attributes. -->
<#import "template.ftl" as layout>
<#import "buttons.ftl" as buttons>
<@layout.registrationLayout ; section>
    <#if section = "header">
        ${msg("webauthn-error-title")}
    <#elseif section = "form">

        <form id="kc-error-credential-form" class="${properties.kcFormClass!}" action="${url.loginAction}"
              method="post" hidden="hidden" data-earthx-execution="${execution}">
            <input type="hidden" id="executionValue" name="authenticationExecution"/>
            <input type="hidden" id="isSetRetry" name="isSetRetry"/>

            <@buttons.actionGroup horizontal=true>
                <@buttons.button id="kc-try-again" name="try-again" label="doTryAgain" />

                <#if isAppInitiatedAction??>
                    <form action="${url.loginAction}" class="${properties.kcFormClass!}" id="kc-webauthn-settings-form"
                          method="post">
                        <@buttons.button id="cancelWebAuthnAIA" name="cancel-aia" label="doCancel" type="secondary"/>
                    </form>
                </#if>
            </@buttons.actionGroup>
        </form>
    </#if>
</@layout.registrationLayout>