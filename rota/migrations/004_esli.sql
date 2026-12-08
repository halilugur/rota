-- Devralan mühendisin düzenleme ekranında ajanla konuşması. Ajanın önerdiği değişiklikler mesajın izlerinde durur.
create table if not exists duzenleme_mesaj (
  id bigserial primary key,
  kayit text not null,
  kisi text not null,
  kim text not null check (kim in ('kisi', 'ajan')),
  metin text not null,
  izler jsonb not null default '[]',
  zaman timestamptz not null default now()
);
create index if not exists duzenleme_mesaj_kayit on duzenleme_mesaj (kayit, kisi, id);
