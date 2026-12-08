/* Rota'nın seçim kutusu: sayfadaki her <select> için kendi düğmemiz ve listemiz.
   Asıl <select> formda kalır ve değeri o taşır; betik çalışmazsa tarayıcının kendi kutusu görünür. */
(function () {
  var acik = null;
  var OK = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  var TIK = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  var sayac = 0;

  function kapat(odakla) {
    if (!acik) return;
    acik.menu.remove();
    acik.dugme.setAttribute('aria-expanded', 'false');
    if (odakla) acik.dugme.focus();
    acik = null;
  }

  function kur(sel) {
    if (sel.dataset.sec || sel.multiple) return;
    sel.dataset.sec = '1';
    var no = ++sayac;
    var sarmal = document.createElement('span');
    sarmal.className = 'sec';
    sel.parentNode.insertBefore(sarmal, sel);
    var dugme = document.createElement('button');
    dugme.type = 'button';
    dugme.className = 'sec__dugme';
    dugme.setAttribute('aria-haspopup', 'listbox');
    dugme.setAttribute('aria-expanded', 'false');
    dugme.disabled = sel.disabled;
    var yazi = document.createElement('span');
    yazi.className = 'sec__yazi';
    dugme.appendChild(yazi);
    dugme.insertAdjacentHTML('beforeend', OK);
    sarmal.appendChild(dugme);
    sarmal.appendChild(sel);
    sel.classList.add('sec__asil');
    sel.tabIndex = -1;
    sel.setAttribute('aria-hidden', 'true');
    var kap = sel.closest('label'), ad = kap && kap.querySelector(':scope > span:not(.sec)');
    var etiket = sel.getAttribute('aria-label') || (ad ? ad.textContent.trim() : '');

    function yaz() {
      var o = sel.options[sel.selectedIndex];
      yazi.textContent = o ? o.textContent.trim() : '';
      dugme.setAttribute('aria-label', (etiket ? etiket + ': ' : '') + yazi.textContent);
    }
    yaz();
    sel.addEventListener('change', yaz);

    function sec(i) {
      var degisti = sel.selectedIndex !== i;
      sel.selectedIndex = i;
      kapat(true);
      if (degisti) sel.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function ac() {
      kapat(false);
      var menu = document.createElement('ul');
      menu.className = 'sec__menu';
      menu.setAttribute('role', 'listbox');
      menu.tabIndex = -1;
      if (etiket) menu.setAttribute('aria-label', etiket);
      var etkin = Math.max(0, sel.selectedIndex);
      Array.prototype.forEach.call(sel.options, function (o, i) {
        var li = document.createElement('li');
        li.id = 'sec-' + no + '-' + i;
        li.setAttribute('role', 'option');
        li.setAttribute('aria-selected', i === sel.selectedIndex ? 'true' : 'false');
        if (o.disabled) li.setAttribute('aria-disabled', 'true');
        var s = document.createElement('span');
        s.textContent = o.textContent.trim();
        li.appendChild(s);
        if (i === sel.selectedIndex) li.insertAdjacentHTML('beforeend', TIK);
        li.addEventListener('click', function () { if (!o.disabled) sec(i); });
        li.addEventListener('mousemove', function () { isaretle(i); });
        menu.appendChild(li);
      });
      function isaretle(i) {
        var eski = menu.querySelector('.is-etkin');
        if (eski) eski.classList.remove('is-etkin');
        etkin = i;
        var li = menu.children[i];
        li.classList.add('is-etkin');
        menu.setAttribute('aria-activedescendant', li.id);
        li.scrollIntoView({ block: 'nearest' });
      }
      function kay(yon) {
        var i = etkin;
        do { i += yon; } while (menu.children[i] && sel.options[i].disabled);
        if (menu.children[i]) isaretle(i);
      }
      var tus = '', sure = 0;
      menu.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowDown') { e.preventDefault(); kay(1); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); kay(-1); }
        else if (e.key === 'Home') { e.preventDefault(); isaretle(0); }
        else if (e.key === 'End') { e.preventDefault(); isaretle(menu.children.length - 1); }
        else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (!sel.options[etkin].disabled) sec(etkin); }
        else if (e.key === 'Escape') { e.preventDefault(); kapat(true); }
        else if (e.key === 'Tab') { kapat(true); }
        else if (e.key.length === 1) {
          clearTimeout(sure);
          tus += e.key.toLocaleLowerCase('tr');
          sure = setTimeout(function () { tus = ''; }, 600);
          for (var i = 0; i < sel.options.length; i++) {
            if (sel.options[i].textContent.trim().toLocaleLowerCase('tr').indexOf(tus) === 0) { isaretle(i); break; }
          }
        }
      });
      document.body.appendChild(menu);
      var r = dugme.getBoundingClientRect(), y = menu.offsetHeight, bosAlt = window.innerHeight - r.bottom - 12, bosUst = r.top - 12;
      var yukari = y > bosAlt && bosUst > bosAlt;
      menu.style.maxHeight = Math.max(120, Math.min(320, yukari ? bosUst : bosAlt)) + 'px';
      menu.style.minWidth = r.width + 'px';
      var sol = Math.min(r.left, window.innerWidth - menu.offsetWidth - 8);
      menu.style.left = Math.max(8, sol) + 'px';
      if (yukari) menu.style.bottom = (window.innerHeight - r.top + 4) + 'px';
      else menu.style.top = (r.bottom + 4) + 'px';
      dugme.setAttribute('aria-expanded', 'true');
      acik = { menu: menu, dugme: dugme };
      isaretle(etkin);
      menu.focus();
    }

    dugme.addEventListener('click', function () { if (acik && acik.dugme === dugme) kapat(true); else ac(); });
    dugme.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); ac(); }
    });
  }

  document.addEventListener('mousedown', function (e) {
    if (acik && !acik.menu.contains(e.target) && !acik.dugme.contains(e.target)) kapat(false);
  });
  window.addEventListener('resize', function () { kapat(false); });
  document.addEventListener('scroll', function (e) { if (acik && !acik.menu.contains(e.target)) kapat(false); }, true);
  document.querySelectorAll('select').forEach(kur);
  document.documentElement.classList.add('sec-hazir');
})();

/* Doğrulama: tarayıcının kendi baloncuğu yerine alanın altında Rota'nın iletisi. */
(function () {
  function temizle(alan) {
    alan.removeAttribute('aria-invalid');
    var kap = alan.closest('fieldset') || alan.parentNode, eski = kap.querySelector(':scope > .alan-hata');
    if (eski) eski.remove();
  }
  document.querySelectorAll('form').forEach(function (form) {
    if (!form.querySelector('[required]')) return;
    form.noValidate = true;
    form.addEventListener('input', function (e) { if (e.target.matches('[aria-invalid]')) temizle(e.target); });
    form.addEventListener('change', function (e) { form.querySelectorAll('[aria-invalid][name="' + e.target.name + '"]').forEach(temizle); });
    form.addEventListener('submit', function (e) {
      var ilk = null, gorulen = {};
      form.querySelectorAll('[required]').forEach(function (alan) {
        var secmeli = alan.type === 'radio' || alan.type === 'checkbox';
        if (secmeli && gorulen[alan.name]) return;
        gorulen[alan.name] = secmeli;
        var bos = secmeli ? !form.querySelector('[name="' + alan.name + '"]:checked') : !alan.value.trim();
        temizle(alan);
        if (!bos) return;
        alan.setAttribute('aria-invalid', 'true');
        var p = document.createElement('p');
        p.className = 'alan-hata';
        p.textContent = secmeli ? 'Lütfen bir seçim yapınız.' : 'Lütfen bu alanı doldurunuz.';
        (alan.closest('fieldset') || alan.parentNode).appendChild(p);
        ilk = ilk || alan;
      });
      if (ilk) { e.preventDefault(); e.stopImmediatePropagation(); ilk.focus(); }
    }, true);
  });
})();

/* Kullanım kolaylıkları: yanlışlıkla silmeye karşı teyit, çift gönderime karşı kilit, kopyalama, dış bağlantılar, adres temizliği. */
(function () {
  /* İşlem sonrası iletiler adreste kalmasın: sayfa yenilenince aynı ileti yeniden görünmez. */
  var u = new URL(location.href), kirli = false;
  ['mesaj', 'hata', 'son', 'yer'].forEach(function (a) { if (u.searchParams.has(a)) { u.searchParams.delete(a); kirli = true; } });
  if (kirli) history.replaceState(null, '', u.pathname + (u.searchParams.toString() ? '?' + u.searchParams : '') + u.hash);

  /* Başka siteye giden bağlantılar yeni sekmede açılır; Rota'daki yerin kaybolmaz. */
  document.querySelectorAll('main a[href^="http"]').forEach(function (a) {
    if (a.host === location.host || a.target) return;
    a.target = '_blank'; a.rel = 'noopener noreferrer';
    var s = document.createElement('span'); s.className = 'visually-hidden'; s.textContent = ' (yeni sekmede açılır)'; a.append(s);
  });

  /* Geri alınması zor işlemler: ilk basışta sorar, ikinci basışta yapar. */
  function sor(form) {
    var dugme = form.querySelector('button[type="submit"], button:not([type])'), kutu = document.createElement('span');
    var evet = document.createElement('button'), hayir = document.createElement('button'), yazi = document.createElement('span');
    kutu.className = 'onay'; kutu.setAttribute('role', 'group');
    yazi.textContent = form.dataset.onay;
    evet.type = 'submit'; evet.className = 'link onay__evet'; evet.textContent = form.dataset.onayEvet || 'Evet';
    hayir.type = 'button'; hayir.className = 'link'; hayir.textContent = 'Vazgeç';
    kutu.append(yazi, evet, hayir);
    function kapat() { kutu.remove(); dugme.hidden = false; delete form.dataset.onaySoruldu; dugme.focus(); }
    hayir.addEventListener('click', kapat);
    kutu.addEventListener('keydown', function (e) { if (e.key === 'Escape') kapat(); });
    dugme.hidden = true; dugme.after(kutu); form.dataset.onaySoruldu = '1'; evet.focus();
  }
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form.dataset.onay && !form.dataset.onaySoruldu) { e.preventDefault(); e.stopImmediatePropagation(); sor(form); }
  }, true);

  /* Gönderilen form bir daha gönderilemez; düğme çalıştığını gösterir. */
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (e.defaultPrevented) return;
    setTimeout(function () {
      form.querySelectorAll('button[type="submit"], button:not([type])').forEach(function (d) { d.disabled = true; d.setAttribute('aria-busy', 'true'); });
    }, 0);
  });
  window.addEventListener('pageshow', function (e) {
    if (e.persisted) document.querySelectorAll('button[aria-busy="true"]').forEach(function (d) { d.disabled = false; d.removeAttribute('aria-busy'); });
  });

  /* Kopyala düğmeleri: metin sayfadaki gizli kaynaktan alınır ve tıklama anında panoya yazılır. */
  function elleKopyala(metin) {
    var a = document.createElement('textarea'); a.value = metin; a.setAttribute('readonly', ''); a.className = 'visually-hidden';
    document.body.append(a); a.select();
    var oldu = false; try { oldu = document.execCommand('copy'); } catch (x) {}
    a.remove();
    return oldu ? Promise.resolve() : Promise.reject();
  }
  /* Kod bloğunu dosya olarak indir: başlıkla başlıyorsa Markdown, değilse düz metin. */
  document.addEventListener('click', function (e) {
    var d = e.target.closest('[data-indir]');
    if (!d) return;
    var metin = d.closest('.md__kod').querySelector('code').textContent, a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([metin + '\n'], { type: 'text/plain;charset=utf-8' }));
    a.download = /^\s*#/.test(metin) ? 'rapor.md' : 'rota.txt';
    document.body.append(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  });
  document.addEventListener('click', function (e) {
    var d = e.target.closest('[data-kopya]');
    if (!d) return;
    var blok = d.closest('.md__kod'), kaynak = blok ? blok.querySelector('code') : document.getElementById(d.dataset.kopya), metin = kaynak ? (blok ? kaynak.textContent : kaynak.value) : '', asil = d.dataset.asil || (d.dataset.asil = d.dataset.ipucu || '');
    var is = navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(metin).catch(function () { return elleKopyala(metin); }) : elleKopyala(metin);
    is.then(function () { d.classList.add('is-oldu'); d.dataset.ipucu = 'Kopyalandı'; }, function () { d.dataset.ipucu = 'Kopyalanamadı; metni seçerek kopyalayabilirsiniz'; }).then(function () {
      d.classList.add('is-ipucu');
      setTimeout(function () { d.classList.remove('is-oldu', 'is-ipucu'); d.dataset.ipucu = asil; }, 2000);
    });
  });
})();

/* Ajanın adımlarını canlı göster: bekleme satırının altına, ajan çalışırken neye baktığı ve arada ne düşündüğü yazılır.
   window.rotaIzle(satir) bir izleme kimliği döner; kimlik istekle birlikte sunucuya gönderilir. */
/* Dibe yapışık kaydırma: kutu en alttayken içerik büyürse (yeni adım, açılan liste, gelen yanıt) eski içerik yukarı kayar,
   alttaki hiçbir şey aşağı itilmez. Kişi yukarı kaydırıp eski mesajlara bakıyorsa yerinden oynatılmaz. */
window.rotaDibeYapis = function (kutu, icerik) {
  if (!kutu || kutu.dataset.yapisik) return;
  kutu.dataset.yapisik = '1';
  var dipte = true;
  kutu.addEventListener('scroll', function () { dipte = kutu.scrollHeight - kutu.scrollTop - kutu.clientHeight < 48; });
  function in_() { if (dipte) kutu.scrollTop = kutu.scrollHeight; }
  if (window.ResizeObserver) new ResizeObserver(in_).observe(icerik || kutu.firstElementChild || kutu);
  new MutationObserver(in_).observe(kutu, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
  in_();
};

window.rotaIzle = function (satir) {
  var kimlik = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
  /* Durum sözcüğü: ajan çalışırken birkaç saniyede bir değişir. */
  var SOZCUKLER = ['Düşünüyor', 'İnceliyor', 'Tartıyor', 'Karşılaştırıyor', 'Süzüyor', 'Derliyor', 'Harmanlıyor', 'İnce eleyip sık dokuyor', 'Toparlıyor', 'Demleniyor'];
  var etiket = satir.querySelector(':scope > span'), sira = Math.floor(Math.random() * SOZCUKLER.length);
  function sozcuk() { if (etiket) etiket.textContent = SOZCUKLER[sira++ % SOZCUKLER.length]; }
  sozcuk();
  var sz = setInterval(sozcuk, 2600);
  /* Tek satır: ajanın şu anki adımı ve kaçıncı adım olduğu. Tıklanınca bütün adımlar, kendi içinde kayan sınırlı bir kutuda açılır;
     adım sayısı ne kadar artarsa artsın ekran uzamaz. Altında, model yazdıkça yanıt akar. */
  var kap = document.createElement('details'), ozet = document.createElement('summary'), son = document.createElement('span'), sayi = document.createElement('span'), liste = document.createElement('ol');
  var akan = document.createElement('div'), gorulen = 0, bas = Date.now(), hedef = '', gosterilen = 0;
  kap.className = 'adimlar'; son.className = 'adimlar__son'; sayi.className = 'adimlar__sayi'; liste.className = 'adimlar__liste';
  akan.className = 'akan'; akan.hidden = true; akan.setAttribute('aria-live', 'off');
  ozet.append(son, sayi); kap.append(ozet, liste); satir.append(kap, akan);
  /* Yazı, gelen parçalar arasında harf harf akar: her karede hedefe doğru birkaç harf açılır. */
  var yz = setInterval(function () {
    if (gosterilen >= hedef.length) return;
    gosterilen = Math.min(hedef.length, gosterilen + Math.max(2, Math.ceil((hedef.length - gosterilen) / 10)));
    akan.textContent = hedef.slice(0, gosterilen);
  }, 33);
  function dur() { clearInterval(z); clearInterval(sz); clearInterval(yz); }
  var z = setInterval(function () {
    if (!document.body.contains(satir) || Date.now() - bas > 600000) { dur(); return; }
    fetch('/ilerleme/' + kimlik, { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : { adimlar: [] }; }).then(function (d) {
      for (; gorulen < d.adimlar.length; gorulen++) {
        var a = d.adimlar[gorulen], li = document.createElement('li');
        li.className = 'adim adim--' + a.tur; li.textContent = a.metin; liste.append(li);
        if (kap.open) liste.scrollTop = liste.scrollHeight;
      }
      var sonAdim = d.adimlar[d.adimlar.length - 1];
      if (d.dusunce) { son.textContent = d.dusunce.replace(/\s+/g, ' ').slice(-90); son.className = 'adimlar__son adim--dusunce'; }
      else if (sonAdim) { son.textContent = sonAdim.metin; son.className = 'adimlar__son adim--' + sonAdim.tur; }
      if (gorulen) sayi.textContent = gorulen + '. adım';
      var metin = d.metin || '';
      if (metin.length < gosterilen || metin.slice(0, gosterilen) !== hedef.slice(0, gosterilen)) gosterilen = 0;  /* yeni bir tur başladı */
      hedef = metin; akan.hidden = !metin;
      if (metin && etiket) { clearInterval(sz); etiket.textContent = 'Yazıyor'; }
    }).catch(function () {});
  }, 400);
  return kimlik;
};

/* Oturum süresi dolduğunda arka plan istekleri 401 alır; sayfa, kaldığı yere dönmek üzere girişe yönlenir. */
(function () {
  var asil = window.fetch;
  if (!asil) return;
  window.fetch = function () {
    return asil.apply(this, arguments).then(function (r) {
      if (r.status === 401 && r.headers.get('x-rota-giris')) location.href = '/giris?sonra=' + encodeURIComponent(location.pathname + location.search);
      return r;
    });
  };
})();

/* Açık bir sayfa, gösterdiği işler değiştiğinde kendini yeniler: adres o anki özeti (iz) verir, sayfadaki özetten farklıysa yenilenir.
   Sekme arka plandayken sorulmaz. Kişi bir alana yazıyorsa ya da bir onay sorusu açıksa sayfa yenilenmez, altta haber verilir. */
window.rotaYenile = function (adres, iz, saniye) {
  var haber = null;
  function mesgul() {
    var x = document.activeElement;
    return (x && /^(INPUT|TEXTAREA)$/.test(x.tagName) && x.type !== 'checkbox' && x.type !== 'radio' && x.value) || document.querySelector('.onay, .sec__menu, [data-onay-soruldu]');
  }
  function haberVer() {
    if (haber) return;
    haber = document.createElement('p'); haber.className = 'oldu yenilik'; haber.setAttribute('role', 'status');
    haber.append('Bu sayfadaki işlerde değişiklik var. ');
    var d = document.createElement('button'); d.type = 'button'; d.className = 'link'; d.textContent = 'Sayfayı yenile';
    d.addEventListener('click', function () { location.reload(); });
    haber.append(d); (document.querySelector('main') || document.body).append(haber);
  }
  function sor() {
    if (document.hidden) return;
    fetch(adres, { headers: { accept: 'application/json' } }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d || d.iz === null || d.iz === undefined || d.iz === iz) return;
      if (mesgul()) haberVer(); else location.reload();
    }).catch(function () {});
  }
  setInterval(sor, (saniye || 5) * 1000);
  document.addEventListener('visibilitychange', sor);
};
