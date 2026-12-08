-- İş, belge ve kod sağlayıcıları birbirinden bağımsızdır: kişinin her biri için ayrı erişim anahtarı olur.
-- Eski kayıtlar ürün adıyla (gitea, gitlab) tutuluyordu; her biri üç role kopyalanır.
insert into kisi_anahtar (kisi, arac, anahtar)
  select a.kisi, r.rol, a.anahtar from kisi_anahtar a cross join (values ('issue'), ('docs'), ('code')) as r(rol)
  where a.arac not in ('issue', 'docs', 'code')
  on conflict (kisi, arac) do nothing;
delete from kisi_anahtar where arac not in ('issue', 'docs', 'code');

-- Bir projenin belge ya da kod sağlayıcısındaki adı, iş sağlayıcısındaki adından farklıysa burada eşlenir.
create table if not exists proje_esleme (
  proje text not null,
  rol text not null check (rol in ('docs', 'code')),
  deger text not null,
  primary key (proje, rol)
);
