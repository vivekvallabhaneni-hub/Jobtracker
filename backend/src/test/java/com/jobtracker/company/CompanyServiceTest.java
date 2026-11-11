package com.jobtracker.company;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class CompanyServiceTest {

    @Test
    void normalizesLegalSuffixesCaseAndPunctuation() {
        assertThat(CompanyService.normalize("Zoho Corporation Pvt. Ltd.")).isEqualTo("zoho");
        assertThat(CompanyService.normalize("  GOOGLE, LLC ")).isEqualTo("google");
        assertThat(CompanyService.normalize("Société Générale")).isEqualTo("societe generale");
        assertThat(CompanyService.normalize("The Company")).isEqualTo("the");
        assertThat(CompanyService.normalize("Inc")).isEqualTo("inc");
    }
}
