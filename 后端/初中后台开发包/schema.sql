-- PostgreSQL 16+，首次在专用空库执行。生产后改用 Alembic 版本迁移。
-- 事务失败会整批回滚。数据库连接凭证与数据库名称由部署环境提供。
BEGIN;
CREATE SCHEMA learning;
SET LOCAL search_path = learning, public;

CREATE TABLE admin_users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), login text UNIQUE NOT NULL,
 password_hash text NOT NULL, role text NOT NULL CHECK(role IN ('owner','editor','viewer')),
 active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), wx_app_id text NOT NULL,
 openid text NOT NULL, active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(wx_app_id,openid)
);
CREATE TABLE students (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES users,
 nickname text NOT NULL, grade smallint NOT NULL CHECK(grade BETWEEN 7 AND 9),
 active boolean NOT NULL DEFAULT true, consent_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(id,user_id)
);
CREATE TABLE subjects (code text PRIMARY KEY, name text UNIQUE NOT NULL);
INSERT INTO subjects VALUES ('math','数学'),('chinese','语文'),('english','英语'),
 ('physics','物理'),('chemistry','化学'),('history','历史'),('geography','地理'),
 ('biology','生物学'),('civics','道德与法治');
CREATE TABLE topics (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), subject_code text NOT NULL REFERENCES subjects,
 grade smallint NOT NULL CHECK(grade BETWEEN 7 AND 9), name text NOT NULL,
 UNIQUE(subject_code,grade,name), UNIQUE(id,subject_code,grade)
);
CREATE TABLE textbooks (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), subject_code text NOT NULL REFERENCES subjects,
 grade smallint NOT NULL CHECK(grade BETWEEN 7 AND 9), edition text NOT NULL,
 publication_year integer, term text NOT NULL CHECK(term IN ('上','下','全')),
 verified boolean NOT NULL DEFAULT false
);
CREATE TABLE chapters (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), textbook_id uuid NOT NULL REFERENCES textbooks,
 parent_id uuid, name text NOT NULL, position integer NOT NULL CHECK(position>=0),
 UNIQUE(id,textbook_id), FOREIGN KEY(parent_id,textbook_id) REFERENCES chapters(id,textbook_id)
);
CREATE TABLE chapter_topics (
 chapter_id uuid NOT NULL REFERENCES chapters, topic_id uuid NOT NULL REFERENCES topics,
 PRIMARY KEY(chapter_id,topic_id)
);
CREATE TABLE sources (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, url text,
 rights_status text NOT NULL DEFAULT 'unknown' CHECK(rights_status IN ('unknown','confirmed','revoked')),
 commercial_allowed boolean NOT NULL DEFAULT false, ai_processing_allowed boolean NOT NULL DEFAULT false,
 license_text text, evidence_ref text, valid_until timestamptz,
 CHECK(rights_status<>'confirmed' OR (commercial_allowed AND evidence_ref IS NOT NULL))
);
CREATE TABLE imports (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), source_id uuid NOT NULL REFERENCES sources,
 file_hash text NOT NULL, status text NOT NULL CHECK(status IN ('preview','committed','failed')),
 result jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(source_id,file_hash)
);
CREATE TABLE questions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), source_id uuid NOT NULL REFERENCES sources,
 external_id text NOT NULL, active boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(source_id,external_id)
);

-- 只验证数据结构与文本去重，数学意义的等价选项需由后端验证器检查。
CREATE FUNCTION valid_choices(a jsonb, correct text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
 SELECT CASE WHEN jsonb_typeof(a)='array' THEN
 jsonb_array_length(a)=4 AND
 (SELECT count(*)=4 AND count(DISTINCT e->>'id')=4
   AND count(DISTINCT btrim(e->>'text'))=4
   AND bool_and(jsonb_typeof(e->'id')='string' AND length(e->>'id')>0
     AND jsonb_typeof(e->'text')='string' AND length(btrim(e->>'text'))>0)
   AND count(*) FILTER(WHERE e->>'id'=correct)=1 FROM jsonb_array_elements(a) e)
 ELSE false END
$$;
CREATE TABLE question_versions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), question_id uuid NOT NULL REFERENCES questions,
 version integer NOT NULL CHECK(version>0), revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 subject_code text NOT NULL REFERENCES subjects, grade smallint NOT NULL CHECK(grade BETWEEN 7 AND 9),
 topic_id uuid NOT NULL, prompt text NOT NULL CHECK(length(btrim(prompt))>0),
 choices jsonb NOT NULL, correct_option_id text NOT NULL,
 explanation text NOT NULL, study_note text NOT NULL DEFAULT '',
 template_id text, content_hash text NOT NULL, import_id uuid REFERENCES imports,
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','VERIFYING','VALIDATED','PUBLISHED','QUARANTINED','RETIRED')),
 validation jsonb NOT NULL DEFAULT '{}', published_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(topic_id,subject_code,grade) REFERENCES topics(id,subject_code,grade),
 UNIQUE(question_id,version), UNIQUE(question_id,content_hash), UNIQUE(id,question_id),
 CHECK(valid_choices(choices,correct_option_id) IS TRUE)
);
CREATE UNIQUE INDEX one_published_version ON question_versions(question_id) WHERE status='PUBLISHED';
CREATE INDEX question_listing ON question_versions(grade,subject_code,status,created_at DESC);
CREATE INDEX question_topic ON question_versions(topic_id,status);

-- 发布校验是最后一道防线。validation 仅允许受限后端写入。
CREATE FUNCTION guard_version() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE s sources%ROWTYPE; q questions%ROWTYPE;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF OLD.status IN ('PUBLISHED','RETIRED') AND
   (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status') THEN
   RAISE EXCEPTION 'Published or retired content is immutable';
  END IF;
  IF OLD.status='RETIRED' AND NEW.status<>'RETIRED' THEN
   RAISE EXCEPTION 'Create a new version to republish';
  END IF;
  IF OLD.status='PUBLISHED' AND NEW.status NOT IN ('PUBLISHED','RETIRED') THEN
   RAISE EXCEPTION 'Published version may only be retired';
  END IF;
 END IF;
 IF NEW.status='PUBLISHED' THEN
  IF TG_OP='INSERT' THEN RAISE EXCEPTION 'Insert a draft first'; END IF;
  IF OLD.status NOT IN ('VALIDATED','PUBLISHED') THEN RAISE EXCEPTION 'Validation required'; END IF;
  SELECT * INTO STRICT q FROM questions WHERE id=NEW.question_id FOR UPDATE;
  SELECT * INTO STRICT s FROM sources WHERE id=q.source_id FOR SHARE;
  IF NOT q.active OR s.rights_status<>'confirmed' OR NOT s.commercial_allowed
   OR s.evidence_ref IS NULL OR (s.valid_until IS NOT NULL AND s.valid_until<=now()) THEN
   RAISE EXCEPTION 'Source unavailable or commercial permission missing';
  END IF;
  IF NOT (NEW.validation @> '{"structure":"passed","unique":"passed","answer":"passed","explanation":"passed","grade":"passed"}'::jsonb)
   OR NEW.validation->>'hash' IS DISTINCT FROM NEW.content_hash
   OR NEW.validation->>'revision' IS DISTINCT FROM NEW.revision::text
   OR length(btrim(NEW.explanation))=0 OR NEW.published_at IS NULL THEN
   RAISE EXCEPTION 'Missing or stale verification';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER version_guard BEFORE INSERT OR UPDATE ON question_versions
 FOR EACH ROW EXECUTE FUNCTION guard_version();

CREATE TABLE model_providers (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, base_url text NOT NULL,
 model_id text NOT NULL, secret_ref text NOT NULL, enabled boolean NOT NULL DEFAULT false,
 free_confirmed boolean NOT NULL DEFAULT false, commercial_confirmed boolean NOT NULL DEFAULT false,
 evidence_ref text, checked_at timestamptz, daily_request_limit integer NOT NULL DEFAULT 100 CHECK(daily_request_limit>0),
 CHECK(NOT enabled OR (free_confirmed AND commercial_confirmed AND evidence_ref IS NOT NULL AND checked_at IS NOT NULL))
);
CREATE TABLE jobs (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), dedupe_key text UNIQUE NOT NULL,
 version_id uuid REFERENCES question_versions, revision integer, provider_id uuid REFERENCES model_providers,
 kind text NOT NULL CHECK(kind IN ('generate','verify','explain','recheck')),
 status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','paused','succeeded','failed','cancelled')),
 payload jsonb NOT NULL DEFAULT '{}', result jsonb, attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0),
 max_attempts integer NOT NULL DEFAULT 3 CHECK(max_attempts>0), run_after timestamptz NOT NULL DEFAULT now(),
 lease_until timestamptz, worker_id text, last_error text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_ready ON jobs(status,run_after);
CREATE TABLE model_calls (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), provider_id uuid NOT NULL REFERENCES model_providers,
 job_id uuid REFERENCES jobs, request_key text UNIQUE NOT NULL,
 status text NOT NULL DEFAULT 'reserved' CHECK(status IN ('reserved','succeeded','failed','unknown')),
 input_tokens integer CHECK(input_tokens>=0), output_tokens integer CHECK(output_tokens>=0),
 billed_fen integer CHECK(billed_fen>=0),
 reserved_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz
);
CREATE INDEX calls_budget ON model_calls(provider_id,reserved_at);
CREATE TABLE review_runs (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), version_id uuid NOT NULL REFERENCES question_versions,
 revision integer NOT NULL, content_hash text NOT NULL, job_id uuid REFERENCES jobs,
 checker text NOT NULL, checker_version text NOT NULL, verdict text NOT NULL,
 evidence jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(job_id,checker,checker_version)
);

CREATE TABLE practice_sessions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), student_id uuid NOT NULL REFERENCES students,
 mode text NOT NULL CHECK(mode IN ('daily','chapter','topic','mistakes','favorites')),
 client_request_id uuid NOT NULL, request_hash text NOT NULL,
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','abandoned')),
 created_at timestamptz NOT NULL DEFAULT now(), completed_at timestamptz,
 UNIQUE(student_id,client_request_id), UNIQUE(id,student_id)
);
CREATE TABLE session_items (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), session_id uuid NOT NULL, student_id uuid NOT NULL,
 question_id uuid NOT NULL, version_id uuid NOT NULL,
 position integer NOT NULL CHECK(position>0), option_order jsonb NOT NULL,
 FOREIGN KEY(session_id,student_id) REFERENCES practice_sessions(id,student_id),
 FOREIGN KEY(version_id,question_id) REFERENCES question_versions(id,question_id),
 UNIQUE(session_id,position), UNIQUE(session_id,question_id), UNIQUE(id,session_id,student_id),
 CHECK(jsonb_typeof(option_order)='array' AND jsonb_array_length(option_order)=4)
);
CREATE TABLE attempts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), item_id uuid UNIQUE NOT NULL,
 session_id uuid NOT NULL, student_id uuid NOT NULL, submission_id uuid NOT NULL,
 option_id text NOT NULL, is_correct boolean NOT NULL,
 status text NOT NULL DEFAULT 'valid' CHECK(status IN ('valid','void')),
 answered_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(item_id,session_id,student_id) REFERENCES session_items(id,session_id,student_id),
 UNIQUE(student_id,submission_id)
);
CREATE INDEX attempts_report ON attempts(student_id,answered_at);
CREATE TABLE mistakes (
 student_id uuid NOT NULL REFERENCES students, question_id uuid NOT NULL REFERENCES questions,
 status text NOT NULL DEFAULT 'due' CHECK(status IN ('due','mastered')),
 wrong_count integer NOT NULL DEFAULT 1 CHECK(wrong_count>=0),
 correct_streak integer NOT NULL DEFAULT 0 CHECK(correct_streak>=0),
 last_attempt_id uuid REFERENCES attempts, next_review_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(student_id,question_id)
);
CREATE TABLE favorites (
 student_id uuid NOT NULL REFERENCES students, question_id uuid NOT NULL REFERENCES questions,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(student_id,question_id)
);
CREATE TABLE feedback (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), student_id uuid NOT NULL REFERENCES students,
 version_id uuid NOT NULL REFERENCES question_versions, category text NOT NULL, detail text NOT NULL,
 status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','reviewing','resolved','dismissed')),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE orders (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES users,
 client_request_id uuid NOT NULL, product_code text NOT NULL, amount_fen integer NOT NULL CHECK(amount_fen>0),
 currency text NOT NULL DEFAULT 'CNY' CHECK(currency='CNY'),
 status text NOT NULL DEFAULT 'created' CHECK(status IN ('created','paid','closed','refunding','refunded')),
 provider_transaction_id text UNIQUE, created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(user_id,client_request_id)
);
CREATE TABLE payment_events (
 provider_event_id text PRIMARY KEY, order_id uuid NOT NULL REFERENCES orders,
 event_type text NOT NULL, payload_hash text NOT NULL, processed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE entitlements (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES users,
 order_id uuid UNIQUE REFERENCES orders, code text NOT NULL,
 starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL,
 revoked_at timestamptz, CHECK(ends_at>starts_at)
);
CREATE TABLE audit_logs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, admin_id uuid REFERENCES admin_users,
 action text NOT NULL, object_type text NOT NULL, object_id text,
 request_id text NOT NULL, detail jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now()
);

-- 公开候选视图不包含答案，仍必须经 API 鉴权、选题和字段白名单输出。
CREATE VIEW available_questions AS
 SELECT v.id AS version_id,v.question_id,v.subject_code,v.grade,v.topic_id,v.prompt,v.choices
 FROM question_versions v JOIN questions q ON q.id=v.question_id JOIN sources s ON s.id=q.source_id
 WHERE v.status='PUBLISHED' AND q.active AND s.rights_status='confirmed' AND s.commercial_allowed
 AND (s.valid_until IS NULL OR s.valid_until>now());
COMMIT;
