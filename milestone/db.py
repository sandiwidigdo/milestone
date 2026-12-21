"""PostgreSQL: connection pool and schema (created / upgraded on start)."""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

SCHEMA = """
create table if not exists users(
  id serial primary key, username text unique not null, name text not null default '', pw text not null,
  is_admin boolean not null default false, active boolean not null default true, created_at timestamptz not null default now());
create table if not exists timelines(
  id serial primary key, name text not null, calendar jsonb not null default '{"days":[0,1,2,3,4],"holidays":[]}',
  currency text not null default 'Rp', rev bigint not null default 0, archived boolean not null default false,
  created_by int references users(id), created_at timestamptz not null default now());
create table if not exists members(
  timeline_id int not null references timelines(id) on delete cascade, user_id int not null references users(id),
  role text not null check (role in ('owner','editor','viewer')), primary key(timeline_id, user_id));
create index if not exists members_user on members(user_id);
create table if not exists tasks(
  id serial primary key, timeline_id int not null references timelines(id) on delete cascade,
  pos double precision not null, level int not null default 0, name text not null,
  start date, finish date, pct real, status text not null default '', priority text not null default '',
  resource text not null default '', notes text not null default '', milestone boolean not null default false,
  bstart date, bfinish date, astart date, afinish date, preds jsonb not null default '[]', cons text not null default '',
  cdate date, bcost numeric, fcost numeric, acost numeric,
  wbs text not null default '', parent boolean not null default false, duration int,
  version int not null default 1, rev bigint not null default 0, deleted boolean not null default false,
  updated_by int references users(id), updated_at timestamptz not null default now());
create index if not exists tasks_tl_rev on tasks(timeline_id, rev);
create index if not exists tasks_tl_pos on tasks(timeline_id, deleted, pos);
create table if not exists audit(
  id bigserial primary key, timeline_id int, task_id int, user_id int, action text not null,
  detail jsonb, at timestamptz not null default now());
create index if not exists audit_tl on audit(timeline_id, at desc);
alter table users add column if not exists email text not null default '';
create table if not exists settings(key text primary key, value jsonb not null);
alter table timelines add column if not exists lead text not null default '';
alter table timelines add column if not exists budget numeric;
alter table timelines add column if not exists resources jsonb not null default '[]';
alter table timelines add column if not exists custom_cols jsonb not null default '[]';
alter table timelines add column if not exists workhours jsonb not null default '{"start":"09:00","end":"18:00"}';
alter table timelines add column if not exists opts jsonb not null default '{}';
alter table tasks add column if not exists work numeric;
alter table tasks add column if not exists deadline date;
alter table tasks add column if not exists ext_id text;
alter table timelines add column if not exists planner_plan text;
alter table timelines add column if not exists status_date date;
alter table tasks add column if not exists custom jsonb not null default '{}';
create table if not exists comments(id bigserial primary key, task_id int not null references tasks(id) on delete cascade,
  timeline_id int not null references timelines(id) on delete cascade, user_id int references users(id), body text not null,
  at timestamptz not null default now());
create index if not exists comments_task on comments(task_id, at);
create table if not exists myday(user_id int not null references users(id) on delete cascade,
  task_id int not null references tasks(id) on delete cascade, day date not null, primary key(user_id, task_id));
alter table tasks add column if not exists created_by int references users(id);
alter table tasks add column if not exists created_at timestamptz;
create table if not exists reactions(comment_id bigint not null references comments(id) on delete cascade,
  user_id int not null references users(id) on delete cascade, emoji text not null, primary key(comment_id, user_id, emoji));
alter table timelines add column if not exists template boolean not null default false;
alter table timelines add column if not exists theme text not null default '';
alter table users add column if not exists prefs jsonb not null default '{}';
create table if not exists goals(id serial primary key, timeline_id int not null references timelines(id) on delete cascade,
  name text not null, notes text not null default '', status text not null default '', target date, tasks jsonb not null default '[]',
  created_by int references users(id), created_at timestamptz not null default now());
create table if not exists portfolios(id serial primary key, name text not null, owner int not null references users(id) on delete cascade,
  timelines jsonb not null default '[]', created_at timestamptz not null default now());
create table if not exists files(id bigserial primary key, task_id int not null references tasks(id) on delete cascade,
  timeline_id int not null references timelines(id) on delete cascade, name text not null, size int not null, user_id int references users(id),
  at timestamptz not null default now());
create table if not exists mail_log(user_id int not null references users(id), day date not null, primary key(user_id, day));
"""

pool = None


def open_pool(url=None):
    global pool
    pool = ConnectionPool(url or config.DATABASE_URL, min_size=2, max_size=config.POOL_MAX,
                          kwargs={"row_factory": dict_row, "autocommit": False}, open=True)
    with pool.connection() as c:
        c.execute(SCHEMA)
    return pool


def close_pool():
    global pool
    if pool:
        pool.close()
        pool = None
