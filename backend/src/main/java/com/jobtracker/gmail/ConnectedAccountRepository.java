package com.jobtracker.gmail;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

public interface ConnectedAccountRepository extends JpaRepository<ConnectedAccount, UUID> {

    Optional<ConnectedAccount> findByUserIdAndProvider(UUID userId, String provider);

    List<ConnectedAccount> findByProviderAndConnectionStatus(String provider, String connectionStatus);
}
