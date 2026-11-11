package com.jobtracker.gmail;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

/** Checks every connected inbox regularly (single backend instance; with several, run it on one only). */
@Configuration
@EnableScheduling
@ConditionalOnProperty(name = "app.gmail.scheduler-enabled", havingValue = "true", matchIfMissing = true)
public class GmailScheduler {

    private final GmailSyncService sync;

    public GmailScheduler(GmailSyncService sync) {
        this.sync = sync;
    }

    @Scheduled(fixedDelayString = "${app.gmail.sync-interval:15m}", initialDelayString = "2m")
    void run() {
        sync.syncAll();
    }
}
