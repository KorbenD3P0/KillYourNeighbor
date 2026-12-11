package com.dienamicengine.killyourneighbor

import org.junit.Assert.*
import org.junit.Test

class GameLinkTest {
    @Test fun personalReturnLink() {
        val l = parseGameLink("https://dienamic-engine.com/kyn/?code=abcd&back=Tok-en_1")!!
        assertEquals(GameLink("ABCD", null, "Tok-en_1"), l)
    }

    @Test fun invitationLink() = assertEquals(GameLink("WXYZ", "K3Y", null), parseGameLink("https://dienamic-engine.com/kyn/?code=WXYZ&key=K3Y"))

    @Test fun plainCodeLink() = assertEquals(GameLink("ABCD", null, null), parseGameLink("https://dienamic-engine.com/kyn/?code=ABCD"))

    @Test fun justTheQueryPart() = assertEquals(GameLink("ABCD", null, "t"), parseGameLink("?code=ABCD&back=t"))

    @Test fun linkInsideAChatMessageWithSpacesAndLineBreaks() {
        val l = parseGameLink("  here you go:\nhttps://dienamic-engine.com/kyn/?code=ab%20cd&back=tok  \nsee you!")!!
        assertEquals("ABCD", l.code)
        assertEquals("tok", l.back)
    }

    @Test fun fragmentIsIgnored() = assertEquals("ABCD", parseGameLink("https://x.example/kyn/?code=ABCD#top")!!.code)

    @Test fun nonLinksAreRejected() {
        for (bad in listOf("", "   ", "hello", "ABCD", "https://dienamic-engine.com/kyn/", "https://x.example/?foo=1", "?code=", "?code=" + "A".repeat(30)))
            assertNull(bad, parseGameLink(bad))
    }

    @Test fun emptyKeyAndBackBecomeNull() = assertEquals(GameLink("ABCD", null, null), parseGameLink("?code=ABCD&key=&back="))
}
