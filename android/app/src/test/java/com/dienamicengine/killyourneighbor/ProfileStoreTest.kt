package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

class ProfileStoreTest {
    private class MapStore(val m: MutableMap<String, String> = mutableMapOf()) : KeyValue {
        override fun get(key: String) = m[key]
        override fun put(key: String, value: String?) { if (value == null) m.remove(key) else m[key] = value }
    }

    private val secret = "Zx9_kQ-AbCdEfGhIjKlMnOpQ"

    @Test fun startsSignedOut() = assertNull(ProfileStore(MapStore()).get())

    @Test fun savesAndReloads() {
        val m = MapStore()
        ProfileStore(m).save(SavedProfile("ABCD2345", secret, "Ann"))
        assertEquals(SavedProfile("ABCD2345", secret, "Ann"), ProfileStore(m).get())
    }

    @Test fun renameKeepsTheRest() {
        val s = ProfileStore(MapStore())
        s.save(SavedProfile("ABCD2345", secret, "Ann"))
        s.rename("Anna")
        assertEquals(SavedProfile("ABCD2345", secret, "Anna"), s.get())
    }

    @Test fun clearSignsOut() {
        val s = ProfileStore(MapStore())
        s.save(SavedProfile("ABCD2345", secret, "Ann")); s.clear()
        assertNull(s.get())
    }

    @Test fun damagedDataMeansSignedOut() = assertNull(ProfileStore(MapStore(mutableMapOf("profile" to "{nope"))).get())

    @Test fun recoveryCodeRoundTrips() {
        val p = SavedProfile("ABCD2345", secret, "Ann")
        assertEquals("ABCD2345" to secret, parseRecoveryCode(p.recoveryCode))
    }

    @Test fun recoveryCodeToleratesSpacesLineBreaksAndLowercaseId() {
        assertEquals("ABCD2345" to secret, parseRecoveryCode("  abcd2345-" + secret.take(10) + "\n" + secret.drop(10) + " "))
    }

    @Test fun notARecoveryCode() {
        for (bad in listOf("", "hello", "ABCD2345", "ABCD2345-short", "ABCD234-" + secret, "ABCD23450-" + secret, "ABCD2345-" + secret + "!", "OOOOOOOO-" + secret))
            assertNull(bad, parseRecoveryCode(bad))
    }
}
