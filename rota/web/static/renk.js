/* Rota'nın kod renklendiricisi: küçük, bağımlılıksız. Dosya uzantısına göre yorum, dizgi, anahtar sözcük, sayı ve adları ayırır.
   window.rotaRenk(kod, yol) kaçırılmış ve <span> ile işaretlenmiş HTML döner. */
(function () {
  function kac(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function sozluk(s) { var o = {}; s.split(' ').forEach(function (k) { o[k] = 1; }); return o; }
  var PY = sozluk('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield match case');
  var PY_SABIT = sozluk('True False None self cls');
  var JS = sozluk('async await break case catch class const continue debugger default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while with yield interface type enum implements public private protected readonly as');
  var JS_SABIT = sozluk('true false null undefined NaN Infinity');
  var GENEL_SABIT = sozluk('true false null yes no on off True False None');

  var DILLER = {
    py: { yorum: /#[^\n]*/, dizgi: /[rRbBfFuU]{0,2}(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?)/, anahtar: PY, sabit: PY_SABIT, dekor: /@[\w.]+/ },
    js: { yorum: /\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/, dizgi: /`(?:\\.|[^`\\])*`?|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?/, anahtar: JS, sabit: JS_SABIT, dekor: /@[\w.]+/ },
    veri: { yorum: /#[^\n]*/, dizgi: /"""[\s\S]*?(?:"""|$)|"(?:\\.|[^"\\\n])*"?|'(?:[^'\n])*'?/, anahtar: {}, sabit: GENEL_SABIT, alan: /^[ \t-]*[\w."-]+(?=\s*[=:])|^\s*\[[^\]\n]*\]/m },
    json: { yorum: /$^/, dizgi: /"(?:\\.|[^"\\\n])*"?/, anahtar: {}, sabit: GENEL_SABIT },
    css: { yorum: /\/\*[\s\S]*?(?:\*\/|$)/, dizgi: /"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?/, anahtar: {}, sabit: {}, alan: /[\w-]+(?=\s*:)|--[\w-]+/ },
    genel: { yorum: /#[^\n]*|\/\/[^\n]*/, dizgi: /"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?/, anahtar: {}, sabit: GENEL_SABIT }
  };
  var UZANTI = { py: 'py', pyi: 'py', js: 'js', mjs: 'js', cjs: 'js', ts: 'js', tsx: 'js', jsx: 'js', java: 'js', kt: 'js', go: 'js', rs: 'js', c: 'js', h: 'js', cpp: 'js', cs: 'js', swift: 'js',
    toml: 'veri', yml: 'veri', yaml: 'veri', ini: 'veri', cfg: 'veri', env: 'veri', sh: 'veri', json: 'json', css: 'css', scss: 'css' };

  function markdown(kod) {
    return kac(kod).split('\n').map(function (s) {
      if (/^\s*#{1,6}\s/.test(s)) return '<span class="k-anahtar">' + s + '</span>';
      if (/^\s*(```|~~~)/.test(s)) return '<span class="k-yorum">' + s + '</span>';
      return s.replace(/`[^`\n]+`/g, '<span class="k-dizgi">$&</span>').replace(/\*\*[^*\n]+\*\*/g, '<span class="k-fonk">$&</span>').replace(/^(\s*)([-*+]|\d+\.)(\s)/, '$1<span class="k-sayi">$2</span>$3');
    }).join('\n');
  }

  window.rotaRenk = function (kod, yol) {
    var uz = (/\.([\w]+)$/.exec(yol || '') || [])[1] || '';
    uz = uz.toLowerCase();
    if (uz === 'md' || uz === 'markdown') return markdown(kod);
    var d = DILLER[UZANTI[uz] || 'genel'];
    var parcalar = [d.yorum.source, d.dizgi.source, (d.dekor || /$^/).source, (d.alan || /$^/).source, '\\b(?:0[xX][\\da-fA-F_]+|\\d[\\d_]*(?:\\.[\\d_]+)?(?:[eE][+-]?\\d+)?)\\b', '[A-Za-z_$][\\w$]*'];
    var ifade = new RegExp(parcalar.map(function (p) { return '(' + p + ')'; }).join('|'), 'gm'), cikti = '', son = 0, m, onceki = '';
    while ((m = ifade.exec(kod))) {
      if (m[0] === '') { ifade.lastIndex++; continue; }
      cikti += kac(kod.slice(son, m.index));
      var t = m[0], sinif = '';
      if (m[1] !== undefined) sinif = 'k-yorum';
      else if (m[2] !== undefined) sinif = 'k-dizgi';
      else if (m[3] !== undefined) sinif = 'k-dekor';
      else if (m[4] !== undefined) sinif = 'k-alan';
      else if (m[5] !== undefined) sinif = 'k-sayi';
      else if (d.anahtar[t] === 1) sinif = 'k-anahtar';
      else if (d.sabit[t] === 1) sinif = 'k-sabit';
      else if (onceki === 'def' || onceki === 'class' || onceki === 'function' || onceki === 'interface') sinif = 'k-tanim';
      else if (kod.charAt(ifade.lastIndex) === '(') sinif = 'k-fonk';
      else if (/^[A-Z]/.test(t) && /[a-z]/.test(t)) sinif = 'k-tur';
      cikti += sinif ? '<span class="' + sinif + '">' + kac(t) + '</span>' : kac(t);
      if (m[6] !== undefined) onceki = t;
      son = ifade.lastIndex;
    }
    return cikti + kac(kod.slice(son));
  };
})();
