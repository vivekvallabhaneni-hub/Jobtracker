package com.jobtracker.user;

import java.time.Instant;
import java.util.UUID;

public record UserDto(UUID id, String name, String email, String profileImage, boolean hasPassword,
                      boolean googleLinked, boolean emailVerified, Instant createdAt) {

    public static UserDto from(User u) {
        return new UserDto(u.getId(), u.getName(), u.getEmail(), u.getProfileImage(),
            u.getPasswordHash() != null, u.getGoogleSub() != null, u.isEmailVerified(), u.getCreatedAt());
    }
}
