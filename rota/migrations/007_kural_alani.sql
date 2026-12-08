-- Takım kuralının hangi ajanlara verileceği ve kuralı kimin eklediği.
alter table kural add column if not exists alan text not null default 'hepsi' check (alan in ('hepsi', 'spec', 'kod'));
alter table kural add column if not exists ekleyen text;
