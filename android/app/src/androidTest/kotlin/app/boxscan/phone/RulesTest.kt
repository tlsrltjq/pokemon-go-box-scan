package app.boxscan.phone

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.boxscan.fixtures.Cases
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * The reading rules are patterns, and a phone reads a pattern with another engine than the computer that the core's
 * tests run on. So the same made-up cases (phone/cases.json, packed with these tests) are answered here once more.
 */
@RunWith(AndroidJUnit4::class)
class RulesTest {
    @Test
    fun thePhoneAnswersTheCasesAsTheComputerDoes() {
        val text = InstrumentationRegistry.getInstrumentation().context.assets.open("cases.json")
            .bufferedReader().use { it.readText() }
        val cases = Cases(text)
        assertTrue(cases.items("screens").size > 100)
        assertTrue(cases.items("scans").isNotEmpty())
        assertEquals(emptyList<String>(), cases.wrongScreens())
        assertEquals(emptyList<String>(), cases.wrongScans())
    }
}
