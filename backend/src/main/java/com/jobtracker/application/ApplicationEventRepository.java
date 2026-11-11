package com.jobtracker.application;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ApplicationEventRepository extends JpaRepository<ApplicationEvent, UUID> {

    List<ApplicationEvent> findByApplicationIdOrderByEventDateAscCreatedAtAsc(UUID applicationId);

    @Query("select e from ApplicationEvent e where e.applicationId in :ids order by e.eventDate desc, e.createdAt desc")
    List<ApplicationEvent> findNewestFirstForApplications(@Param("ids") Collection<UUID> ids);
}
