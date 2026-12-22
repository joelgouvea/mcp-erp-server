CREATE TABLE IF NOT EXISTS companies (
    id   integer PRIMARY KEY,
    name text NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id         integer PRIMARY KEY,
    company_id integer NOT NULL REFERENCES companies,
    username   text    NOT NULL UNIQUE,
    role       text    NOT NULL CHECK (role IN ('viewer', 'operator')),
    token_hash text    NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS orders (
    company_id integer NOT NULL REFERENCES companies,
    number     integer NOT NULL,
    customer   text    NOT NULL,
    status     text    NOT NULL,
    version    integer NOT NULL DEFAULT 1,
    PRIMARY KEY (company_id, number)
);

CREATE TABLE IF NOT EXISTS order_events (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id       integer     NOT NULL,
    order_number     integer     NOT NULL,
    actor_id         integer     NOT NULL REFERENCES users,
    request_id       text        NOT NULL,
    from_status      text        NOT NULL,
    to_status        text        NOT NULL,
    expected_version integer     NOT NULL,
    reason           text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (company_id, order_number) REFERENCES orders,
    UNIQUE (company_id, request_id)
);
