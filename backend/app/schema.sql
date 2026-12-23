create table if not exists chambers (
    id          text primary key,
    name        text not null,
    sla_max_c   numeric(4,1) not null default 8.0,
    created_at  timestamptz not null default now()
);

create table if not exists bookings (
    id                   uuid primary key default gen_random_uuid(),
    chamber_id           text not null references chambers(id),
    farmer_name          text not null,
    crates               integer not null check (crates > 0),
    hours                integer not null check (hours > 0),
    rate_paise           integer not null default 200,
    amount_paise         integer not null,
    status               text not null default 'created',
    razorpay_order_id    text unique,
    razorpay_payment_id  text unique,
    otp_hash             text,
    otp_expires_at       timestamptz,
    starts_at            timestamptz,
    ends_at              timestamptz,
    created_at           timestamptz not null default now()
);

create table if not exists telemetry (
    id           bigserial primary key,
    chamber_id   text not null references chambers(id),
    epoch        integer not null default 1,
    seq          bigint not null,
    ts           bigint not null,
    temp         numeric(5,1) not null,
    humidity     numeric(5,1) not null,
    door_open    boolean not null,
    mains_ok     boolean not null,
    prev_hash    char(64) not null,
    hash         char(64) not null,
    received_at  timestamptz not null default now(),
    unique (chamber_id, epoch, seq)
);

create table if not exists unlock_events (
    id            bigserial primary key,
    booking_id    uuid not null references bookings(id),
    chamber_id    text not null references chambers(id),
    requested_at  timestamptz not null default now(),
    acked_at      timestamptz
);

create table if not exists fault_events (
    id            bigserial primary key,
    booking_id    uuid references bookings(id),
    chamber_id    text not null references chambers(id),
    kind          text not null check (kind in ('operator', 'user')),
    reason        text not null,
    telemetry_seq bigint,
    detected_at   timestamptz not null default now()
);

create table if not exists refunds (
    id                 bigserial primary key,
    booking_id         uuid not null unique references bookings(id),
    razorpay_refund_id text unique,
    amount_paise       integer not null,
    status             text not null,
    created_at         timestamptz not null default now()
);

create table if not exists webhook_events (
    event_id     text primary key,
    event_type   text not null,
    received_at  timestamptz not null default now()
);

insert into chambers (id, name) values ('CH-04', 'FrostPay Chamber 04')
on conflict (id) do nothing;
alter table telemetry add column if not exists sig char(64);

create table if not exists payments (
    id            bigserial primary key,
    booking_id    uuid not null references bookings(id),
    order_id      text not null,
    payment_id    text not null unique,
    amount_paise  integer not null,
    source        text not null,
    verified_at   timestamptz not null default now()
);

create table if not exists access_codes (
    booking_id       uuid primary key references bookings(id),
    code_hash        char(64) not null,
    expires_at       timestamptz not null,
    failed_attempts  integer not null default 0,
    used_at          timestamptz
);

alter table unlock_events add column if not exists cmd_id text;
create unique index if not exists unlock_events_cmd_id on unlock_events (cmd_id);

-- Milestone 4: the judge records one final verdict per booking
alter table bookings add column if not exists verdict text;

-- M4 hardening (additive)
alter table telemetry add column if not exists linked boolean not null default true;
alter table refunds add column if not exists attempts integer not null default 0;
alter table refunds add column if not exists updated_at timestamptz not null default now();
