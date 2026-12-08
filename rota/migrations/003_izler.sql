-- Ajanın bir yanıtı yazarken neye baktığı ve hangi eylemi önerdiği, mesajla birlikte durur.
alter table talep_mesaj add column if not exists izler jsonb not null default '[]';
