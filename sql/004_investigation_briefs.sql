
-- OutbreakIQ Module 06: Investigation Briefs
-- Review this migration before executing in MySQL Workbench.

CREATE TABLE IF NOT EXISTS investigation_briefs (
    brief_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    alert_id BIGINT UNSIGNED NOT NULL,

    status ENUM('pending', 'generated', 'failed')
        NOT NULL DEFAULT 'pending',

    model_name VARCHAR(150) NOT NULL,
    prompt_version VARCHAR(50) NOT NULL,

    evidence_payload JSON NOT NULL,
    brief_response JSON NULL,

    failure_details TEXT NULL,
    attempt_count INT UNSIGNED NOT NULL DEFAULT 0,

    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    generated_at DATETIME(6) NULL,

    PRIMARY KEY (brief_id),

    UNIQUE KEY uq_investigation_brief_generation (
        alert_id,
        model_name,
        prompt_version
    ),

    KEY idx_investigation_brief_alert (alert_id),
    KEY idx_investigation_brief_status (status),

    CONSTRAINT fk_investigation_brief_alert
        FOREIGN KEY (alert_id)
        REFERENCES anomaly_alerts (alert_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;
