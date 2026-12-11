package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

class PushBookTest {
    private class MapStore(val m: MutableMap<String, String> = mutableMapOf()) : KeyValue {
        override fun get(key: String) = m[key]
        override fun put(key: String, value: String?) { if (value == null) m.remove(key) else m[key] = value }
    }

    @Test fun startsOff() = assertFalse(PushBook(MapStore()).enabled())

    @Test fun enabledIsRemembered() {
        val m = MapStore()
        PushBook(m).setEnabled(true)
        assertTrue(PushBook(m).enabled())
        PushBook(m).setEnabled(false)
        assertFalse(PushBook(m).enabled())
    }

    @Test fun everythingIsPendingAtFirst() = assertEquals(listOf("A", "B"), PushBook(MapStore()).pending("t1", listOf("A", "B")))

    @Test fun registeredGamesAreNotPendingAgain() {
        val b = PushBook(MapStore())
        b.markRegistered("t1", "A")
        assertEquals(listOf("B"), b.pending("t1", listOf("A", "B")))
    }

    @Test fun aNewTokenMeansEverythingIsPendingAgain() {
        val b = PushBook(MapStore())
        b.markRegistered("t1", "A")
        assertEquals(listOf("A", "B"), b.pending("t2", listOf("A", "B")))
        b.markRegistered("t2", "B")                                     // registering under the new token forgets the old one's games
        assertEquals(listOf("A"), b.pending("t2", listOf("A", "B")))
        assertEquals("t2" to setOf("B"), b.registered().let { it.first to it.second })
    }

    @Test fun aGameThatGoesAwayCanBeRegisteredAgainLater() {
        val b = PushBook(MapStore())
        b.markRegistered("t1", "A")
        b.markGone("A")
        assertEquals(listOf("A"), b.pending("t1", listOf("A")))
        b.markGone("NOPE")                                              // harmless
    }

    @Test fun clearForgetsAll() {
        val b = PushBook(MapStore())
        b.markRegistered("t1", "A")
        b.clearRegistered()
        assertEquals(null to emptySet<String>(), b.registered())
    }

    @Test fun damagedDataMeansRegisterAgain() {
        val m = MapStore(mutableMapOf("push-reg" to "{nope"))
        assertEquals(listOf("A"), PushBook(m).pending("t", listOf("A")))
    }
}
