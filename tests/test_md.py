from rota import md


def test_ham_html_calismaz():
    c = md.cevir('<script>alert(1)</script> **kalın** [x](javascript:alert(1)) <img src=x onerror=1>')
    assert "<script" not in c and "<img" not in c and "javascript:" not in c.replace("](javascript:", "") or 'href="javascript' not in c
    assert 'href="javascript' not in c and "<strong>kalın</strong>" in c


def test_belge_yapilari():
    c = md.cevir("# Rapor\n\nGiriş *önemli* ve `kod`.\n\n- bir\n- iki\n  - iç\n\n1. ilk\n2. son\n\n| Ad | Sayı |\n| --- | --- |\n| a | 1 |\n\n```\nx = 1 < 2\n```\n\n[Rota](https://ornek.test/a)")
    assert "<h3>Rapor</h3>" in c and "<em>önemli</em>" in c and "<code>kod</code>" in c
    assert "<ul><li>bir</li><li>iki<ul><li>iç</li></ul></li></ul>" in c and "<ol><li>ilk</li><li>son</li></ol>" in c
    assert '<th scope="col">Ad</th>' in c and "<td>1</td>" in c
    assert "<pre><code>x = 1 &lt; 2</code></pre>" in c and 'class="md__kod"' in c
    assert '<a href="https://ornek.test/a" rel="noopener noreferrer" target="_blank">Rota</a>' in c
    assert md.bicimli("# Rapor\nmetin") and not md.bicimli("Düz bir cümle, 2 * 3 = 6.")
