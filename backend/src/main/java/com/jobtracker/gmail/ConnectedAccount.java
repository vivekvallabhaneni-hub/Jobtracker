package com.jobtracker.gmail;

import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

/** A linked external account (here: the user's Gmail). Tokens are stored encrypted, never in plain text. */
@Entity
@Table(name = "connected_accounts")
@Getter
@Setter
public class ConnectedAccount {

    public static final String GMAIL = "GMAIL";
    public static final String ACTIVE = "ACTIVE";
    public static final String EXPIRED = "EXPIRED";

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @Column(nullable = false, updatable = false)
    private UUID userId;

    @Column(nullable = false, length = 32)
    private String provider;

    @Column(nullable = false)
    private String providerAccountId;

    private String providerEmail;

    @Column(columnDefinition = "text")
    private String accessTokenEncrypted;

    @Column(columnDefinition = "text")
    private String refreshTokenEncrypted;

    private Instant tokenExpiry;

    @Column(columnDefinition = "text")
    private String scopes;

    @Column(nullable = false, length = 32)
    private String connectionStatus = ACTIVE;

    private Instant lastSyncedAt;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private Instant createdAt;

    @UpdateTimestamp
    @Column(nullable = false)
    private Instant updatedAt;
}
