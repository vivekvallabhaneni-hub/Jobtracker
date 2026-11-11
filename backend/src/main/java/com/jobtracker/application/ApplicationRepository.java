package com.jobtracker.application;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.jobtracker.application.Enums.ApplicationStatus;
import com.jobtracker.application.Enums.Platform;

import jakarta.persistence.LockModeType;

public interface ApplicationRepository extends JpaRepository<Application, UUID>, JpaSpecificationExecutor<Application> {

    @Override
    @EntityGraph(attributePaths = "company")
    Page<Application> findAll(Specification<Application> spec, Pageable pageable);

    @EntityGraph(attributePaths = "company")
    Optional<Application> findByIdAndUserId(UUID id, UUID userId);

    @EntityGraph(attributePaths = "company")
    Optional<Application> findFirstByUserIdAndPlatformAndExternalJobId(UUID userId, Platform platform, String externalJobId);

    @EntityGraph(attributePaths = "company")
    Optional<Application> findFirstByUserIdAndJobUrlOrderByCreatedAtDesc(UUID userId, String jobUrl);

    @EntityGraph(attributePaths = "company")
    List<Application> findByUserIdOrderByApplicationDateDesc(UUID userId);

    @Query("select a.currentStatus, count(a) from Application a "
        + "where a.userId = :userId and a.archivedAt is null group by a.currentStatus")
    List<Object[]> countActiveByStatus(@Param("userId") UUID userId);

    @Query("select a.platform, count(a) from Application a where a.userId = :userId group by a.platform")
    List<Object[]> countByPlatform(@Param("userId") UUID userId);

    long countByUserId(UUID userId);

    @Query("select count(a) from Application a where a.userId = :userId and a.archivedAt is null "
        + "and (a.needsCompany = true or a.needsTitle = true)")
    long countNeedingDetails(@Param("userId") UUID userId);

    /** Row lock used while enrichment writes, so two concurrent runs can't both apply (and double-log) the same result. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select a from Application a where a.id = :id")
    Optional<Application> findByIdForUpdate(@Param("id") UUID id);

    long countByUserIdAndArchivedAtIsNotNull(UUID userId);

    long countByUserIdAndCurrentStatus(UUID userId, ApplicationStatus status);

    long countByUserIdAndApplicationDateGreaterThanEqual(UUID userId, Instant from);

    /** Applications that reached one of the given statuses at any point (now or in their history). */
    @Query("select count(a) from Application a where a.userId = :userId and (a.currentStatus in :statuses "
        + "or exists (select 1 from ApplicationEvent e where e.applicationId = a.id and e.toStatus in :statuses))")
    long countEverReached(@Param("userId") UUID userId, @Param("statuses") Collection<ApplicationStatus> statuses);
}
