package com.jobtracker.gmail;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface EmailMessageRepository extends JpaRepository<EmailMessage, UUID> {

    Optional<EmailMessage> findByIdAndUserId(UUID id, UUID userId);

    @Query("select e.providerMessageId from EmailMessage e where e.userId = :userId and e.providerMessageId in :ids")
    List<String> findKnownProviderIds(@Param("userId") UUID userId, @Param("ids") Collection<String> ids);

    List<EmailMessage> findByUserIdAndProcessingStatusOrderByReceivedAtDesc(UUID userId, String processingStatus, Pageable page);

    @Query("select e from EmailMessage e where e.userId = :userId and e.processingStatus <> 'IGNORED' order by e.receivedAt desc")
    List<EmailMessage> findRelevant(@Param("userId") UUID userId, Pageable page);

    long countByUserIdAndProcessingStatus(UUID userId, String processingStatus);
}
