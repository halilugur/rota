<#macro registrationLayout bodyClass="" displayInfo=false displayMessage=true displayRequiredFields=false>
<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>${msg("rotaSayfaBasligi")}</title>
<link rel="icon" type="image/svg+xml" href="${url.resourcesPath}/img/logo.svg">
<link rel="preconnect" href="https://api.fontshare.com" crossorigin>
<link rel="preconnect" href="https://cdn.fontshare.com" crossorigin>
<link href="https://api.fontshare.com/v2/css?f[]=general-sans@400,500,600&display=swap" rel="stylesheet">
<#if properties.styles?has_content><#list properties.styles?split(' ') as style><link rel="stylesheet" href="${url.resourcesPath}/${style}"></#list></#if>
</head>
<body>
<div class="giris">
  <aside class="pano">
    <p class="pano__ad"><svg viewBox="4 4 24 26" width="26" height="28" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M10 23V9h7.5a4.5 4.5 0 0 1 0 9H10"/><path d="M16 18l5.2 4.8"/></g><circle cx="10" cy="24.5" r="2.5" fill="currentColor"/><circle class="pano__son" cx="23" cy="24.5" r="2.4" fill="none" stroke-width="2.2"/></svg><span>Rota</span></p>
    <svg class="pano__yol" viewBox="4 4 24 26" aria-hidden="true" preserveAspectRatio="xMidYMid meet">
      <path class="pano__cizgi" pathLength="1" d="M10 23V9h7.5a4.5 4.5 0 0 1 0 9H10"/>
      <path class="pano__cizgi pano__cizgi--2" pathLength="1" d="M16 18l5.2 4.8"/>
      <circle class="pano__bas" cx="10" cy="24.5" r="1.4"/>
      <circle class="pano__hedef" cx="22.6" cy="24.4" r="1.5"/>
    </svg>
    <div class="pano__soz">
      <p class="pano__slogan">${msg("rotaSlogan")}</p>
      <p>${msg("rotaAciklama")}</p>
    </div>
  </aside>
  <main class="form">
    <div class="form__ic">
      <h1><#nested "header"></h1>
      <#if displayMessage && message?has_content && (message.type != 'warning' || !isAppInitiatedAction??)>
      <p class="ileti ileti--${message.type}" role="<#if message.type = 'error'>alert<#else>status</#if>">${kcSanitize(message.summary)?no_esc}</p>
      </#if>
      <#nested "form">
      <#if displayInfo><div class="form__bilgi"><#nested "info"></div></#if>
    </div>
  </main>
</div>
</body>
</html>
</#macro>
