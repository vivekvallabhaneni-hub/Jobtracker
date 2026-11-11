package com.jobtracker.application;

import java.util.UUID;

/** Published when an application was saved with a placeholder company/role; handled after the transaction commits. */
public record ApplicationNeedsEnrichment(UUID applicationId) {}
