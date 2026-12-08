<#import "template.ftl" as layout>
<@layout.registrationLayout displayMessage=!messagesPerField.existsError('username','password'); section>
    <#if section = "header">
        ${msg("rotaGirisBasligi")}
    <#elseif section = "form">
        <p class="form__alt">${msg("rotaGirisAciklama")}</p>
        <#assign hatali = messagesPerField.existsError('username','password')>
        <form class="alanlar" action="${url.loginAction}" method="post" onsubmit="this.querySelector('[name=login]').setAttribute('aria-busy','true')">
            <#if hatali><p class="ileti ileti--error" id="giris-hata" role="alert">${kcSanitize(messagesPerField.getFirstError('username','password'))?no_esc}</p></#if>
            <#if !usernameHidden??>
            <div class="alan">
                <label class="etiket" for="username">${msg("rotaKullaniciAdi")}</label>
                <input class="girdi" id="username" name="username" type="text" value="${(login.username!'')}" autofocus autocomplete="username" autocapitalize="none" spellcheck="false" required
                       <#if hatali>aria-invalid="true" aria-describedby="giris-hata"</#if>>
            </div>
            </#if>
            <div class="alan">
                <label class="etiket" for="password">${msg("rotaParola")}</label>
                <input class="girdi" id="password" name="password" type="password" autocomplete="current-password" required
                       <#if hatali>aria-invalid="true" aria-describedby="giris-hata"</#if>>
            </div>
            <input type="hidden" id="id-hidden-input" name="credentialId" <#if auth.selectedCredential?has_content>value="${auth.selectedCredential}"</#if>>
            <button class="btn btn--ink btn--tam" name="login" id="kc-login" type="submit">${msg("rotaGirisYap")}</button>
        </form>
    </#if>
</@layout.registrationLayout>
