-- JKG 战队数据平台 · Supabase Schema
-- 在 Supabase Dashboard → SQL Editor 里执行此文件（新建库用）

-- 成员表
create table if not exists members (
  id serial primary key,
  name varchar(20) not null unique,       -- 代号：YG / ZHX / AS ...
  game_ids text[] not null default '{}',  -- 可多个游戏 ID
  join_date date not null default current_date,
  color varchar(20) default '#60a5fa'     -- 前端展示用主题色
);

-- 场次表（每一局）
create table if not exists sessions (
  id serial primary key,
  date date not null,
  game_sequence integer not null default 1,  -- 当天第几局（自动分配）
  result varchar(10) not null check (result in ('win', 'loss')),
  created_at timestamptz default now(),
  unique(date, game_sequence)
);

-- 每局每人数据
create table if not exists player_stats (
  id serial primary key,
  session_id integer not null references sessions(id) on delete cascade,
  member_id integer not null references members(id),
  hero varchar(50),
  game_id varchar(50),                                   -- 本场使用的具体账号
  position varchar(10) check (position in ('对抗路', '发育路', '打野', '中路', '辅助') or position is null),
  mvp boolean not null default false,
  rating varchar(10),                                    -- 完整评价标签：如"金牌游走""银牌发育路""顶级对抗路"
  score decimal(5,1) not null default 0.0,               -- 王者荣耀综合评分
  kills integer not null default 0,
  deaths integer not null default 0,
  assists integer not null default 0,
  damage integer not null default 0,
  damage_taken integer not null default 0,
  healing integer not null default 0,
  gold integer not null default 0,
  unique(session_id, member_id)
);

-- 初始化成员数据
insert into members (name, game_ids, color, join_date) values
  ('YG',  array['赤豸胤八', '奈茶的雪'],          '#f59e0b', current_date),
  ('ZHX', array['你干嘛'],                          '#10b981', current_date),
  ('AS',  array['3Ni+2Co', '难道我是蛆？'],         '#ef4444', current_date),
  ('FG',  array['白鲤诗曰'],                        '#8b5cf6', current_date),
  ('KG',  array['八旬轮椅打野'],                    '#06b6d4', current_date),
  ('JY',  array['TES.jackl0ve', '态度兑现承诺'],    '#f97316', current_date),
  ('W',   array['钝角仙人掌'],                      '#84cc16', current_date)
on conflict (name) do nothing;
