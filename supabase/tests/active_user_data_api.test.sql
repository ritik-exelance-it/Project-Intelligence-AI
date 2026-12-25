BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SET LOCAL search_path = public, extensions;

SELECT plan(12);

SELECT ok(
    has_schema_privilege('authenticated', 'private', 'USAGE')
    AND NOT has_schema_privilege('anon', 'private', 'USAGE')
    AND has_function_privilege(
        'authenticated', 'private.is_active_user()', 'EXECUTE'
    )
    AND NOT has_function_privilege(
        'anon', 'private.is_active_user()', 'EXECUTE'
    ),
    'active-user helper is available only to authenticated policy evaluation'
);

SELECT ok(
    NOT has_table_privilege('anon', 'public.projects', 'SELECT')
    AND NOT has_table_privilege('anon', 'public.projects', 'INSERT')
    AND has_table_privilege('authenticated', 'public.projects', 'SELECT')
    AND NOT has_table_privilege('authenticated', 'public.projects', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.projects', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.projects', 'DELETE'),
    'project Data API is authenticated and read-only'
);

SELECT ok(
    NOT has_table_privilege('anon', 'public.documents', 'SELECT')
    AND NOT has_table_privilege('authenticated', 'public.documents', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.documents', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.documents', 'DELETE')
    AND NOT has_table_privilege('authenticated', 'public.document_versions', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.document_versions', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.document_versions', 'DELETE'),
    'clients cannot write documents or server-managed version fields'
);

SELECT ok(
    NOT has_table_privilege('authenticated', 'public.profiles', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.profiles', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.profiles', 'DELETE'),
    'clients cannot create or change profile activation data'
);

INSERT INTO auth.users (
    id, instance_id, aud, role, email, encrypted_password,
    email_confirmed_at, created_at, updated_at,
    raw_app_meta_data, raw_user_meta_data
) VALUES
    ('11111111-1111-4111-8111-111111111111', NULL, 'authenticated',
     'authenticated', 'active-a@example.test', '', NOW(), NOW(), NOW(), '{}', '{}'),
    ('22222222-2222-4222-8222-222222222222', NULL, 'authenticated',
     'authenticated', 'active-b@example.test', '', NOW(), NOW(), NOW(), '{}', '{}'),
    ('33333333-3333-4333-8333-333333333333', NULL, 'authenticated',
     'authenticated', 'inactive@example.test', '', NOW(), NOW(), NOW(), '{}', '{}');

INSERT INTO public.profiles (id, email, is_active) VALUES
    ('11111111-1111-4111-8111-111111111111', 'active-a@example.test', true),
    ('22222222-2222-4222-8222-222222222222', 'active-b@example.test', true),
    ('33333333-3333-4333-8333-333333333333', 'inactive@example.test', false)
ON CONFLICT (id) DO UPDATE
SET email = EXCLUDED.email,
    is_active = EXCLUDED.is_active;

INSERT INTO public.projects (id, name, slug, created_by) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'Shared project A', 'active-project-a',
     '11111111-1111-4111-8111-111111111111'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'Shared project B', 'active-project-b',
     '22222222-2222-4222-8222-222222222222');

INSERT INTO public.documents (id, project_id, title, uploaded_by) VALUES
    ('cccccccc-cccc-4ccc-8ccc-cccccccccccc',
     'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'Shared document A',
     '11111111-1111-4111-8111-111111111111');

SET LOCAL ROLE authenticated;
SELECT set_config(
    'request.jwt.claim.sub',
    '11111111-1111-4111-8111-111111111111',
    true
);

SELECT is(
    (SELECT count(*) FROM public.projects),
    2::bigint,
    'active user A can read projects created by both users'
);
SELECT is(
    (SELECT count(*) FROM public.documents),
    1::bigint,
    'active user A can read shared documents'
);
SELECT is(
    (SELECT count(*) FROM public.profiles),
    1::bigint,
    'active user A can read only their own profile'
);
SELECT throws_ok(
    $$INSERT INTO public.projects (name, slug, created_by, status)
      VALUES ('Forged project', 'forged-project', 
              '22222222-2222-4222-8222-222222222222', 'archived')$$,
    '42501',
    NULL,
    'client cannot submit project identity or status fields'
);

RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT set_config(
    'request.jwt.claim.sub',
    '33333333-3333-4333-8333-333333333333',
    true
);
SELECT is((SELECT count(*) FROM public.projects), 0::bigint,
    'deactivated user cannot read shared projects');
SELECT is((SELECT count(*) FROM public.documents), 0::bigint,
    'deactivated user cannot read shared documents');
SELECT is((SELECT count(*) FROM public.profiles), 0::bigint,
    'deactivated user cannot read profiles');
SELECT ok(NOT private.is_active_user(),
    'active-user helper rejects the deactivated user');

RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
