package com.jobtracker.gmail;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ApplicationEmailMappingRepository extends JpaRepository<ApplicationEmailMapping, UUID> {

    List<ApplicationEmailMapping> findByEmailMessageId(UUID emailMessageId);

    List<ApplicationEmailMapping> findByEmailMessageIdIn(Collection<UUID> emailMessageIds);

    Optional<ApplicationEmailMapping> findByApplicationIdAndEmailMessageId(UUID applicationId, UUID emailMessageId);
}
