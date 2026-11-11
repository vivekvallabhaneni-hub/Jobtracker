package com.jobtracker.enrichment;

import java.util.concurrent.Executor;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import com.jobtracker.application.ApplicationNeedsEnrichment;

/** Runs enrichment in the background once the saving transaction has committed, so saving stays fast. */
@Component
public class EnrichmentTrigger {

    private static final Logger log = LoggerFactory.getLogger(EnrichmentTrigger.class);

    @Configuration
    static class ExecutorConfig {
        @Bean(name = "enrichmentExecutor")
        ThreadPoolTaskExecutor enrichmentExecutor() {
            ThreadPoolTaskExecutor ex = new ThreadPoolTaskExecutor();
            ex.setCorePoolSize(2);
            ex.setMaxPoolSize(4);
            ex.setQueueCapacity(200);
            ex.setThreadNamePrefix("enrich-");
            return ex;
        }
    }

    private final EnrichmentService service;
    private final Executor executor;
    private final boolean async;

    public EnrichmentTrigger(EnrichmentService service, @org.springframework.beans.factory.annotation.Qualifier("enrichmentExecutor") Executor executor,
                             @Value("${app.enrichment.async:true}") boolean async) {
        this.service = service;
        this.executor = executor;
        this.async = async;
    }

    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
    public void on(ApplicationNeedsEnrichment event) {
        Runnable job = () -> {
            try {
                log.debug("Enrichment for {}: {}", event.applicationId(), service.enrich(event.applicationId()));
            } catch (RuntimeException e) {
                log.warn("Enrichment crashed for {}", event.applicationId(), e);
            }
        };
        if (async) executor.execute(job); else job.run();
    }
}
