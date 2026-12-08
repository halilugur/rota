-- Kod ve test ajanının çalışırken attığı adımlar: okuduğu dosya, yaptığı düzenleme, çalıştırdığı komut. Salt okunur izleme içindir.
create table if not exists ajan_adim (
  id bigserial primary key,
  kayit text not null,
  rol text not null,
  kod_tabani text not null default '',
  tur text not null,
  veri jsonb not null default '{}',
  zaman timestamptz not null default now()
);
create index if not exists ajan_adim_kayit on ajan_adim (kayit, id);
