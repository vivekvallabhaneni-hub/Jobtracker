package com.jobtracker.application;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.CreationTimestamp;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.EventSource;
import com.jobtracker.application.Enums.EventType;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

/** One entry in an application's timeline. Append-only. */
@Entity
@Table(name = "application_events")
@Getter
@Setter
public class ApplicationEvent {

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @Column(nullable = false, updatable = false)
    private UUID applicationId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 48)
    private EventType eventType;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 32)
    private EventSource eventSource;

    @Column(columnDefinition = "text")
    private String eventDescription;

    @Enumerated(EnumType.STRING)
    @Column(length = 32)
    private ApplicationStatus fromStatus;

    @Enumerated(EnumType.STRING)
    @Column(length = 32)
    private ApplicationStatus toStatus;

    @Column(nullable = false)
    private Instant eventDate;

    @Column(precision = 4, scale = 3)
    private BigDecimal confidenceScore;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private Instant createdAt;

    public static ApplicationEvent of(UUID applicationId, EventType type, EventSource source, String description) {
        ApplicationEvent e = new ApplicationEvent();
        e.setApplicationId(applicationId);
        e.setEventType(type);
        e.setEventSource(source);
        e.setEventDescription(description);
        e.setEventDate(Instant.now());
        return e;
    }
}
