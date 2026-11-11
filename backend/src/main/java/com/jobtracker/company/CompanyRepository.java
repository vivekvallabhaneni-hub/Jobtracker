package com.jobtracker.company;

import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface CompanyRepository extends JpaRepository<Company, UUID> {

    Optional<Company> findByNormalizedName(String normalizedName);

    /** Race-safe insert: concurrent captures of the same company never fail on the unique index. */
    @Modifying
    @Query(value = "INSERT INTO companies (name, normalized_name) VALUES (:name, :normalized) "
        + "ON CONFLICT (normalized_name) DO NOTHING", nativeQuery = true)
    void insertIfAbsent(@Param("name") String name, @Param("normalized") String normalized);
}
