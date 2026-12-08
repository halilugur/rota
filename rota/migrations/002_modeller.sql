-- Model seçimi: proje varsayılanı (proje yöneticisi) ve talep başına seçim (talebi anlatan kişi).
alter table proje_ayar add column if not exists modeller jsonb not null default '{}';
alter table talep add column if not exists modeller jsonb not null default '{}';
