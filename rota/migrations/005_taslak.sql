-- Düzenleyicide yazılan ama henüz dala işlenmemiş içerik. Her duraklamada buraya yazılır; dala işlenince silinir.
create table if not exists duzenleme_taslak (
  kayit text not null,
  kisi text not null,
  kod_tabani text not null,
  yol text not null,
  icerik text not null,
  zaman timestamptz not null default now(),
  primary key (kayit, kisi, kod_tabani, yol)
);
