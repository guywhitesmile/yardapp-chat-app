# MongoDB collections — structure only (generated 2026-12-04 from the preview database)

No document VALUES are included. Field lists are the union of keys seen in up to 200 current documents, so collections that are empty in preview show no fields (their shape is defined only in code). There are no formal Pydantic/ODM models for stored documents: documents are built as Python dicts in each module (see `core.base_doc`). Indexes listed are those actually present.

## accounts  — 0 document(s)
Fields: (no documents in preview)

## administrations  — 0 document(s)
Indexes: occurrence_key_1 (unique): [('occurrence_key', 1)]; horse_id_1_local_date_1: [('horse_id', 1), ('local_date', 1)]

Fields: (no documents in preview)

## ai_usage  — 305 document(s)
Fields: `at`, `chars`, `id`, `kind`, `model`, `ok`

## appointments  — 0 document(s)
Fields: (no documents in preview)

## attachments  — 0 document(s)
Indexes: id_1 (unique): [('id', 1)]; hash_1: [('hash', 1)]

Fields: (no documents in preview)

## audit  — 1514 document(s)
Indexes: at_1: [('at', 1)]; entity_1_entity_id_1: [('entity', 1), ('entity_id', 1)]

Fields: `action`, `actor`, `at`, `data`, `data.active`, `data.cancelled`, `data.code`, `data.count`, `data.created`, `data.edited`, `data.from`, `data.idx`, `data.intent`, `data.key`, `data.occurrences`, `data.reason`, `data.ref`, `data.ref.collection`, `data.ref.id`, `data.ref.ids`, `data.role`, `data.source`, `data.title`, `data.to`, `data.version`, `entity`, `entity_id`, `id`

## barns  — 0 document(s)
Fields: (no documents in preview)

## channels  — 7 document(s)
Indexes: id_1 (unique): [('id', 1)]; dm_key_1 (unique): [('dm_key', 1)]

Fields: `confidential`, `created_at`, `icon`, `id`, `name`, `photo`, `restricted`, `sort_order`, `type`, `yard_id`

## charge_candidates  — 1 document(s)
Indexes: idempotency_key_1 (unique): [('idempotency_key', 1)]; status_1: [('status', 1)]; service_date_1: [('service_date', 1)]; horse_id_1: [('horse_id', 1)]

Fields: `account_id`, `amount`, `approved_at`, `created_at`, `created_by`, `currency`, `description`, `dup_matches`, `dup_status`, `event_ids`, `from_chat`, `history`, `history[].action`, `history[].at`, `history[].by`, `history[].note`, `horse_id`, `id`, `idempotency_hash`, `idempotency_key`, `note`, `posted_at`, `quantity`, `received_at`, `rule_id`, `rule_version`, `service_code`, `service_date`, `share`, `source`, `source.channel_id`, `source.message_id`, `source.service_request_id`, `status`, `unit_price`, `updated_at`, `vat_rate`, `version`, `yard_id`

## charge_rules  — 0 document(s)
Fields: (no documents in preview)

## config  — 3 document(s)
Fields: `key`, `updated_at`, `updated_by`, `value`, `value.accounts`, `value.admin_demo`, `value.barn_a`, `value.hs`, `value.racing`, `value.staff_a`, `value.trainer`, `value.vet`

## diary_reviews  — 0 document(s)
Fields: (no documents in preview)

## events  — 11 document(s)
Indexes: id_1 (unique): [('id', 1)]; horse_ids_1_occurred_at_1: [('horse_ids', 1), ('occurred_at', 1)]; local_date_1: [('local_date', 1)]

Fields: `created_at`, `created_by`, `data`, `horse_ids`, `id`, `local_date`, `occurred_at`, `recorded_at`, `ref`, `ref.collection`, `ref.id`, `ref.subtype`, `source`, `source.at`, `source.author_id`, `source.auto`, `source.channel_id`, `source.clarification`, `source.clarified_by`, `source.message_id`, `source.model`, `source.prompt_version`, `source.proposal_id`, `source.text`, `status`, `summary`, `type`, `updated_at`, `version`, `yard_id`

## export_batches  — 0 document(s)
Fields: (no documents in preview)

## external_transactions  — 0 document(s)
Fields: (no documents in preview)

## horse_owners  — 0 document(s)
Fields: (no documents in preview)

## horses  — 4 document(s)
Indexes: id_1 (unique): [('id', 1)]; name_1: [('name', 1)]; barn_id_1_status_1: [('barn_id', 1), ('status', 1)]; external_yardman_id_1 (unique): [('external_yardman_id', 1)]

Fields: `aliases`, `barn_id`, `created_at`, `created_by`, `discovery_evidence`, `external_id_verified`, `external_yardman_id`, `id`, `location`, `location.label`, `location.type`, `name`, `needs_review`, `register_source`, `replay_batch`, `status`, `unnamed_id`, `updated_at`, `version`, `yard_id`

## import_batches  — 0 document(s)
Indexes: committed_checksum_1 (unique): [('committed_checksum', 1)]

Fields: (no documents in preview)

## incidents  — 0 document(s)
Fields: (no documents in preview)

## invoice_lines  — 0 document(s)
Indexes: invoice_id_1: [('invoice_id', 1)]

Fields: (no documents in preview)

## invoices  — 0 document(s)
Indexes: file_hash_1 (unique): [('file_hash', 1)]; supplier_norm_1_invoice_number_1: [('supplier_norm', 1), ('invoice_number', 1)]

Fields: (no documents in preview)

## jobs  — 2 document(s)
Indexes: dedupe_key_1 (unique): [('dedupe_key', 1)]; status_1_run_at_1: [('status', 1), ('run_at', 1)]; payload.task_id_1: [('payload.task_id', 1)]

Fields: `attempts`, `cancel_reason`, `created_at`, `dedupe_key`, `finished_at`, `id`, `payload`, `run_at`, `started_at`, `status`, `type`, `updated_at`

## mailbox_ingestions  — 0 document(s)
Indexes: message_id_1 (unique): [('message_id', 1)]

Fields: (no documents in preview)

## measurements  — 0 document(s)
Indexes: horse_id_1_occurred_at_1: [('horse_id', 1), ('occurred_at', 1)]; local_date_1: [('local_date', 1)]

Fields: (no documents in preview)

## memberships  — 12 document(s)
Indexes: channel_id_1_user_id_1 (unique): [('channel_id', 1), ('user_id', 1)]; user_id_1: [('user_id', 1)]

Fields: `archived`, `channel_id`, `favorite`, `id`, `last_read_at`, `pinned`, `replay_batch`, `user_id`

## messages  — 11 document(s)
Indexes: id_1 (unique): [('id', 1)]; channel_id_1_created_at_1: [('channel_id', 1), ('created_at', 1)]; author_id_1_client_id_1 (unique): [('author_id', 1), ('client_id', 1)]

Fields: `acks`, `attachment_ids`, `author_id`, `channel_id`, `classification`, `client_id`, `created_at`, `id`, `kind`, `mentions`, `reactions`, `replay_batch`, `replay_key`, `reply_to`, `server_received_at`, `text`, `transcript`, `yard_id`

## movements  — 0 document(s)
Fields: (no documents in preview)

## notifications  — 0 document(s)
Indexes: dedupe_key_1 (unique): [('dedupe_key', 1)]; user_id_1_created_at_1: [('user_id', 1), ('created_at', 1)]

Fields: (no documents in preview)

## observations  — 1 document(s)
Fields: `created_at`, `created_by`, `horse_id`, `id`, `kind`, `notes`, `occurred_at`, `planned_for`, `source`, `source.at`, `source.auto`, `source.channel_id`, `source.message_id`, `source.model`, `source.prompt_version`, `source.proposal_id`, `source.text`, `status`, `subtype`, `text`, `version`

## outbox  — 12 document(s)
Indexes: status_1_created_at_1: [('status', 1), ('created_at', 1)]

Fields: `attempts`, `created_at`, `id`, `payload`, `payload.event_id`, `payload.type`, `processed_at`, `status`, `type`

## plans  — 3 document(s)
Fields: `category`, `completed_at`, `completion_source`, `completion_source.at`, `completion_source.author_id`, `completion_source.auto`, `completion_source.channel_id`, `completion_source.message_id`, `completion_source.model`, `completion_source.prompt_version`, `completion_source.proposal_id`, `completion_source.text`, `confidence`, `created_at`, `created_by`, `day_keys`, `history`, `history[].at`, `history[].by`, `history[].source`, `history[].source.at`, `history[].source.auto`, `history[].source.channel_id`, `history[].source.message_id`, `history[].source.model`, `history[].source.prompt_version`, `history[].source.proposal_id`, `history[].source.text`, `history[].status`, `horse_id`, `horse_ids`, `id`, `kind`, `needs_verification`, `notes`, `occurred_at`, `origin_type`, `planned_date`, `planned_for`, `replay_batch`, `source`, `source.at`, `source.author_id`, `source.auto`, `source.channel_id`, `source.message_id`, `source.model`, `source.prompt_version`, `source.proposal_id`, `source.text`, `status`, `subtype`, `text`, `time_specified`, `updated_at`, `verification`, `version`, `why`

## proposals  — 10 document(s)
Indexes: message_id_1 (unique): [('message_id', 1)]; status_1: [('status', 1)]

Fields: `author_id`, `channel_id`, `classification`, `created_at`, `id`, `items`, `items[].assignee_id`, `items[].assignee_mention`, `items[].assignee_name`, `items[].billable`, `items[].category`, `items[].charge_hint`, `items[].confidence`, `items[].conversation`, `items[].conversation[].at`, `items[].conversation[].by`, `items[].conversation[].name`, `items[].conversation[].text`, `items[].date_ambiguous`, `items[].dose`, `items[].due_local`, `items[].duration`, `items[].end_date`, `items[].flags`, `items[].frequency`, `items[].horse_mentions`, `items[].horses`, `items[].horses[].candidates`, `items[].horses[].horse_id`, `items[].horses[].mention`, `items[].horses[].name`, `items[].horses[].status`, `items[].idx`, `items[].measure_type`, `items[].missing`, `items[].new_due_local`, `items[].notes`, `items[].occurred_local`, `items[].priority`, `items[].product`, `items[].questions`, `items[].ref`, `items[].ref.collection`, `items[].ref.id`, `items[].ref.ids`, `items[].ref.note`, `items[].ref_task`, `items[].ref_task.due`, `items[].ref_task.due_at`, `items[].ref_task.id`, `items[].ref_task.title`, `items[].resolved_at`, `items[].resolved_by`, `items[].route`, `items[].routing`, `items[].service`, `items[].start_date`, `items[].status`, `items[].summary`, `items[].task_ref`, `items[].title`, `items[].type`, `items[].unit`, `items[].value`, `items[].value_unit`, `items[].why`, `message_id`, `model`, `prompt_version`, `replay_batch`, `source_attachment_ids`, `source_text`, `status`

## push_subscriptions  — 0 document(s)
Indexes: endpoint_1 (unique): [('endpoint', 1)]

Fields: (no documents in preview)

## race_entries  — 0 document(s)
Fields: (no documents in preview)

## races  — 0 document(s)
Fields: (no documents in preview)

## reconciliation_issues  — 0 document(s)
Fields: (no documents in preview)

## service_requests  — 3 document(s)
Indexes: horse_id_1_status_1: [('horse_id', 1), ('status', 1)]

Fields: `appointment_id`, `completed_at`, `completed_by`, `created_at`, `created_by`, `detail`, `horse_id`, `id`, `notes`, `outcome`, `priority`, `provider`, `requested_for`, `service`, `source`, `source.at`, `source.auto`, `source.channel_id`, `source.message_id`, `source.model`, `source.prompt_version`, `source.proposal_id`, `source.text`, `status`, `updated_at`, `version`, `yard_id`

## staff_assignments  — 0 document(s)
Indexes: barn_id_1_shift_1: [('barn_id', 1), ('shift', 1)]

Fields: (no documents in preview)

## status_checks  — 0 document(s)
Indexes: id (unique): [('id', 1)]; timestamp_desc: [('timestamp', -1)]

Fields: (no documents in preview)

## task_series  — 0 document(s)
Fields: (no documents in preview)

## task_transitions  — 20 document(s)
Indexes: task_id_1: [('task_id', 1)]

Fields: `actor`, `at`, `id`, `reason`, `task_id`, `to`

## tasks  — 0 document(s)
Indexes: id_1 (unique): [('id', 1)]; assignee_id_1_status_1: [('assignee_id', 1), ('status', 1)]; due_at_1: [('due_at', 1)]; occurrence_key_1 (unique): [('occurrence_key', 1)]

Fields: (no documents in preview)

## treatment_instructions  — 1 document(s)
Indexes: id_1 (unique): [('id', 1)]; horse_id_1: [('horse_id', 1)]

Fields: `authorised_by`, `created_at`, `created_by`, `dose`, `end_date`, `frequency`, `horse_id`, `id`, `missing`, `prescriber`, `product`, `reason`, `route`, `source`, `source.at`, `source.channel_id`, `source.clarification`, `source.clarified_by`, `source.message_id`, `source.proposal_id`, `source.text`, `start_date`, `status`, `times_local`, `unit`, `updated_at`, `version`, `withdrawal_info`, `yard_id`

## trips  — 0 document(s)
Fields: (no documents in preview)

## users  — 6 document(s)
Indexes: user_id_1 (unique): [('user_id', 1)]

Fields: `active`, `barn_ids`, `created_at`, `demo`, `email`, `env`, `id`, `name`, `preview_role`, `replay_batch`, `role`, `stand_in`, `user_id`, `whatsapp_name`, `yard_id`

## yardman_mock_transactions  — 0 document(s)
Fields: (no documents in preview)

