-- Base en ligne de Willow (V4). À coller dans Supabase : SQL Editor > New query > Run.
-- Peut être relancé sans rien perdre.
--
-- Une ligne par réglage et par compte. Chacun ne voit et ne touche que ses
-- propres lignes (RLS). Sans connexion, rien n'est accessible.

create table if not exists public.settings (
    user_id    uuid        not null default auth.uid()
                           references auth.users (id) on delete cascade,
    key        text        not null check (key ~ '^[a-z_]+(\.[a-z_]+)+$' and length(key) <= 80),
    value      jsonb       not null check (octet_length(value::text) <= 1000000),
    changed_at timestamptz not null,
    primary key (user_id, key)
);

alter table public.settings drop constraint if exists settings_value_check;
alter table public.settings add constraint settings_value_check
    check (octet_length(value::text) <= 1000000);

alter table public.settings enable row level security;

revoke all on public.settings from public, anon, authenticated;
grant select, insert, update, delete on public.settings to authenticated;

drop policy if exists "own settings" on public.settings;
create policy "own settings" on public.settings
    for all to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

-- Le changement le plus récent gagne, réglage par réglage. Une date dans le
-- futur (horloge de PC déréglée) est ramenée à maintenant.
create or replace function public.settings_before_write() returns trigger
language plpgsql set search_path = '' as $$
begin
    new.changed_at := least(new.changed_at, now());
    if tg_op = 'UPDATE' then
        if new.changed_at < old.changed_at then
            return null;  -- plus ancien que ce qui est en ligne : ignoré
        end if;
    elsif (select count(*) from public.settings s
           where s.user_id = new.user_id and s.key <> new.key) >= 200 then
        raise exception 'too many settings';
    end if;
    return new;
end;
$$;

drop trigger if exists settings_before_write on public.settings;
create trigger settings_before_write before insert or update on public.settings
    for each row execute function public.settings_before_write();

-- « Supprimer mon compte » : efface le compte connecté, et lui seul. Ses
-- réglages partent avec (on delete cascade).
create or replace function public.delete_my_account() returns void
language sql security definer set search_path = '' as $$
    delete from auth.users where id = auth.uid();
$$;

revoke all on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;
revoke all on function public.settings_before_write() from public, anon, authenticated;
