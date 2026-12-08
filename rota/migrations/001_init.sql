create table if not exists kisi (
  id text primary key,
  ad text not null,
  eposta text
);

-- Kişinin araçlara kendi adına bağlandığı anahtarlar. Üretimde şifreli saklanmalıdır.
create table if not exists kisi_anahtar (
  kisi text not null references kisi(id),
  arac text not null,
  anahtar text not null,
  primary key (kisi, arac)
);

create table if not exists grup (
  proje text not null,
  adim text not null,
  ad text not null,
  primary key (proje, adim)
);

create table if not exists grup_uye (
  proje text not null,
  adim text not null,
  kisi text not null references kisi(id),
  primary key (proje, adim, kisi)
);

create table if not exists proje_ayar (
  proje text primary key,
  yonetici text references kisi(id),
  tek_kisi_yasak boolean not null default true
);

create table if not exists kod_tabani (
  proje text not null,
  ad text not null,
  eski boolean not null default false,
  hatirla boolean not null default false,
  primary key (proje, ad)
);

create table if not exists talep (
  id bigserial primary key,
  sahip text not null references kisi(id),
  proje text not null,
  ad text not null default 'Yeni talep',
  kayit text,
  ozet jsonb not null default '{}'::jsonb,
  kod_tabanlari jsonb not null default '[]'::jsonb,
  olusturma timestamptz not null default now(),
  guncelleme timestamptz not null default now(),
  silinme timestamptz
);

create table if not exists talep_mesaj (
  id bigserial primary key,
  talep bigint not null references talep(id),
  kim text not null check (kim in ('kisi', 'ajan')),
  metin text not null,
  zaman timestamptz not null default now()
);

create table if not exists is_kuyrugu (
  id bigserial primary key,
  tur text not null,
  yuk jsonb not null default '{}'::jsonb,
  anahtar text,
  calisma_zamani timestamptz not null default now(),
  durum text not null default 'bekliyor' check (durum in ('bekliyor', 'calisiyor', 'bitti', 'basarisiz')),
  deneme int not null default 0,
  alinma timestamptz,
  nabiz timestamptz,
  sonuc jsonb,
  olusturma timestamptz not null default now()
);
create unique index if not exists is_kuyrugu_anahtar on is_kuyrugu (anahtar) where durum in ('bekliyor', 'calisiyor');
create index if not exists is_kuyrugu_sira on is_kuyrugu (calisma_zamani) where durum = 'bekliyor';

create table if not exists olay (
  id text primary key,
  zaman timestamptz not null default now()
);

create table if not exists harcama (
  id bigserial primary key,
  zaman timestamptz not null default now(),
  kisi text,
  proje text,
  kayit text,
  adim text not null,
  model text not null,
  girdi int not null default 0,
  cikti int not null default 0
);

create table if not exists kural (
  id bigserial primary key,
  kapsam text not null check (kapsam in ('kisi', 'proje')),
  sahip text not null,
  metin text not null,
  olusturma timestamptz not null default now()
);

create table if not exists denetim (
  id bigserial primary key,
  zaman timestamptz not null default now(),
  kim text not null,
  eylem text not null,
  konu text not null,
  ayrinti jsonb not null default '{}'::jsonb
);

-- Denetim kaydı yalnızca eklenir.
create or replace function denetim_degismez() returns trigger language plpgsql as $$
begin
  raise exception 'denetim kaydı değiştirilemez';
end $$;
drop trigger if exists denetim_koru on denetim;
create trigger denetim_koru before update or delete on denetim for each row execute function denetim_degismez();
