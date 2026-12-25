BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SET LOCAL search_path = public, extensions;

SELECT plan(21);

SELECT ok(
    NOT has_table_privilege('anon', 'public.conversations', 'SELECT')
    AND NOT has_table_privilege('anon', 'public.conversations', 'INSERT')
    AND NOT has_table_privilege('anon', 'public.conversations', 'UPDATE')
    AND NOT has_table_privilege('anon', 'public.conversations', 'DELETE')
    AND NOT has_table_privilege('authenticated', 'public.conversations', 'SELECT')
    AND NOT has_table_privilege('authenticated', 'public.conversations', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.conversations', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.conversations', 'DELETE'),
    'direct grants are revoked on conversations'
);
SELECT ok(
    NOT has_table_privilege('anon', 'public.messages', 'SELECT')
    AND NOT has_table_privilege('anon', 'public.messages', 'INSERT')
    AND NOT has_table_privilege('anon', 'public.messages', 'UPDATE')
    AND NOT has_table_privilege('anon', 'public.messages', 'DELETE')
    AND NOT has_table_privilege('authenticated', 'public.messages', 'SELECT')
    AND NOT has_table_privilege('authenticated', 'public.messages', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.messages', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.messages', 'DELETE'),
    'direct grants are revoked on messages'
);
SELECT ok(
    NOT has_table_privilege('anon', 'public.message_feedback', 'SELECT')
    AND NOT has_table_privilege('anon', 'public.message_feedback', 'INSERT')
    AND NOT has_table_privilege('anon', 'public.message_feedback', 'UPDATE')
    AND NOT has_table_privilege('anon', 'public.message_feedback', 'DELETE')
    AND NOT has_table_privilege('authenticated', 'public.message_feedback', 'SELECT')
    AND NOT has_table_privilege('authenticated', 'public.message_feedback', 'INSERT')
    AND NOT has_table_privilege('authenticated', 'public.message_feedback', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.message_feedback', 'DELETE'),
    'direct grants are revoked on message_feedback'
);
SELECT ok(
    NOT has_table_privilege('anon', 'public.profiles', 'UPDATE')
    AND NOT has_table_privilege('authenticated', 'public.profiles', 'UPDATE'),
    'clients cannot update profile activation state'
);

INSERT INTO auth.users (
    id, instance_id, aud, role, email, encrypted_password,
    email_confirmed_at, created_at, updated_at,
    raw_app_meta_data, raw_user_meta_data
) VALUES
    ('11111111-1111-4111-8111-111111111111', NULL, 'authenticated',
     'authenticated', 'owner-a@example.test', '', NOW(), NOW(), NOW(), '{}', '{}'),
    ('22222222-2222-4222-8222-222222222222', NULL, 'authenticated',
     'authenticated', 'owner-b@example.test', '', NOW(), NOW(), NOW(), '{}', '{}');

INSERT INTO public.profiles (id, email) VALUES
    ('11111111-1111-4111-8111-111111111111', 'owner-a@example.test'),
    ('22222222-2222-4222-8222-222222222222', 'owner-b@example.test')
ON CONFLICT (id) DO UPDATE
SET email = EXCLUDED.email,
    is_active = COALESCE(public.profiles.is_active, false);

INSERT INTO public.conversations (id, user_id, title) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
     '11111111-1111-4111-8111-111111111111', 'Conversation A'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
     '22222222-2222-4222-8222-222222222222', 'Conversation B');

INSERT INTO public.messages (id, conversation_id, role, content) VALUES
    ('cccccccc-cccc-4ccc-8ccc-cccccccccccc',
     'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'user', 'Message A'),
    ('dddddddd-dddd-4ddd-8ddd-dddddddddddd',
     'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'user', 'Message B');

INSERT INTO public.message_feedback (id, message_id, user_id, rating) VALUES
    ('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
     'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
     '11111111-1111-4111-8111-111111111111', 'helpful'),
    ('ffffffff-ffff-4fff-8fff-ffffffffffff',
     'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
     '22222222-2222-4222-8222-222222222222', 'helpful'),
    ('99999999-9999-4999-8999-999999999999',
     'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
     '22222222-2222-4222-8222-222222222222', 'helpful');

GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.conversations, public.messages, public.message_feedback
TO authenticated;

SET LOCAL ROLE authenticated;
SELECT set_config(
    'request.jwt.claim.sub',
    '11111111-1111-4111-8111-111111111111',
    true
);

SELECT throws_ok(
    $$UPDATE public.profiles
      SET is_active = false
      WHERE id = '11111111-1111-4111-8111-111111111111'$$,
    '42501',
    NULL,
    'user A cannot change their own activation state'
);
SELECT is(
    (SELECT count(*) FROM public.conversations),
    1::bigint,
    'user A reads only their conversation'
);
SELECT is(
    (SELECT count(*) FROM public.messages),
    1::bigint,
    'user A reads only messages in their conversation'
);
SELECT is(
    (SELECT count(*) FROM public.message_feedback),
    1::bigint,
    'user A reads only feedback in their conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.conversations (user_id, title)
      VALUES ('22222222-2222-4222-8222-222222222222', 'Cross-owner')$$,
    '42501',
    NULL,
    'user A cannot create a conversation for user B'
);
SELECT throws_ok(
    $$INSERT INTO public.messages (conversation_id, role, content)
      VALUES ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'user', 'Cross-owner')$$,
    '42501',
    NULL,
    'user A cannot add a message to user B conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.message_feedback (message_id, user_id, rating)
      VALUES (
        'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
        '11111111-1111-4111-8111-111111111111',
        'helpful'
      )$$,
    '42501',
    NULL,
    'user A cannot add feedback to user B conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.message_feedback (message_id, user_id, rating)
      VALUES (
        'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        '22222222-2222-4222-8222-222222222222',
        'helpful'
      )$$,
    '42501',
    NULL,
    'user A cannot create feedback owned by user B'
);
SELECT throws_ok(
    $$UPDATE public.conversations
      SET user_id = '22222222-2222-4222-8222-222222222222'
      WHERE id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'$$,
    '42501',
    NULL,
    'user A cannot transfer their conversation to user B'
);
SELECT throws_ok(
    $$UPDATE public.messages
      SET conversation_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
      WHERE id = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc'$$,
    '42501',
    NULL,
    'user A cannot move a message into user B conversation'
);
SELECT throws_ok(
    $$UPDATE public.message_feedback
      SET message_id = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd'
      WHERE id = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee'$$,
    '42501',
    NULL,
    'user A cannot move feedback into user B conversation'
);

RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT set_config(
    'request.jwt.claim.sub',
    '22222222-2222-4222-8222-222222222222',
    true
);

SELECT is(
    (SELECT count(*) FROM public.conversations),
    1::bigint,
    'user B reads only their conversation'
);
SELECT is(
    (SELECT count(*) FROM public.messages),
    1::bigint,
    'user B reads only messages in their conversation'
);
SELECT is(
    (SELECT count(*) FROM public.message_feedback),
    1::bigint,
    'user B reads only feedback in their conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.conversations (user_id, title)
      VALUES ('11111111-1111-4111-8111-111111111111', 'Cross-owner')$$,
    '42501',
    NULL,
    'user B cannot create a conversation for user A'
);
SELECT throws_ok(
    $$INSERT INTO public.messages (conversation_id, role, content)
      VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'user', 'Cross-owner')$$,
    '42501',
    NULL,
    'user B cannot add a message to user A conversation'
);
SELECT throws_ok(
    $$INSERT INTO public.message_feedback (message_id, user_id, rating)
      VALUES (
        'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        '22222222-2222-4222-8222-222222222222',
        'helpful'
      )$$,
    '42501',
    NULL,
    'user B cannot add feedback to user A conversation'
);

SELECT * FROM finish();
ROLLBACK;
