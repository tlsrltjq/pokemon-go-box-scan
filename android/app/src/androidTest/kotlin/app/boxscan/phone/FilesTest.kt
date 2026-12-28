package app.boxscan.phone

import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.DocumentsContract.Root
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * What the phone's file picker is told about the saved scans (ScanFiles): one place called "박스 스캔" with the scan
 * files in it, which can be read and nothing else. The picker's own screen is not opened here.
 */
@RunWith(AndroidJUnit4::class)
class FilesTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val resolver = context.contentResolver
    private val folder = ScanFiles.folder(context)
    private val scan = File(folder, "박스 스캔 2027-01-15 080000.boxscan")
    private val other = File(folder, "notes.txt")
    private val outside = File(context.filesDir, "outside.boxscan")

    @Before
    fun files() {
        folder.mkdirs()
        scan.writeBytes(byteArrayOf(80, 75, 3, 4, 5))
        other.writeText("not a scan")
        outside.writeText("not in the folder")
    }

    @After
    fun clean() {
        listOf(scan, other, outside).forEach { it.delete() }
    }

    @Test
    fun thePickerSeesOnePlaceWithTheScans() {
        val roots = rows(DocumentsContract.buildRootsUri(ScanFiles.AUTHORITY))
        assertEquals(listOf("박스 스캔"), roots.map { it[Root.COLUMN_TITLE] })
        val root = roots[0].getValue(Root.COLUMN_DOCUMENT_ID).orEmpty()
        // Nothing can be made or put there.
        assertEquals("${Root.FLAG_LOCAL_ONLY or Root.FLAG_SUPPORTS_RECENTS}", roots[0][Root.COLUMN_FLAGS])

        val place = rows(DocumentsContract.buildDocumentUri(ScanFiles.AUTHORITY, root))
        assertEquals(listOf(Document.MIME_TYPE_DIR), place.map { it[Document.COLUMN_MIME_TYPE] })

        val children = rows(DocumentsContract.buildChildDocumentsUri(ScanFiles.AUTHORITY, root))
        // The picker cuts a long name off, so the time comes first there.
        val mine = children.filter { it[Document.COLUMN_DISPLAY_NAME] == "1월 15일 8시 00분 박스 스캔.boxscan" }
        assertEquals(children.toString(), 1, mine.size)
        assertEquals(ScanFiles.MIME, mine[0][Document.COLUMN_MIME_TYPE])
        assertEquals("5", mine[0][Document.COLUMN_SIZE])
        assertEquals("0", mine[0][Document.COLUMN_FLAGS])  // not to be written, renamed or removed
        val names = children.map { it[Document.COLUMN_DISPLAY_NAME].orEmpty() }
        assertTrue(names.toString(), names.all { it.endsWith(".boxscan") })
        val recent = rows(DocumentsContract.buildRecentDocumentsUri(ScanFiles.AUTHORITY, root))
        assertEquals(children.take(10), recent)
        assertEquals("other.boxscan", ScanFiles.title("other.boxscan"))
    }

    @Test
    fun aScanCanBeReadAndNothingElse() {
        val uri = ScanFiles.uri(scan)
        assertArrayEquals(scan.readBytes(), resolver.openInputStream(uri)!!.use { it.readBytes() })
        refused("writing") { resolver.openFileDescriptor(uri, "w")?.close() }
        refused("writing") { resolver.openFileDescriptor(uri, "rw")?.close() }
        for (name in listOf(other.name, "../${outside.name}", "..", "", "없는 파일.boxscan", ".boxscan")) {
            val wrong = DocumentsContract.buildDocumentUri(ScanFiles.AUTHORITY, name)
            refused("“$name”") { resolver.openInputStream(wrong)?.close() }
        }
    }

    private fun refused(what: String, work: () -> Unit) {
        try {
            work()
        } catch (_: Exception) {
            return
        }
        fail("$what was not refused")
    }

    /** A query's rows, every value as text. */
    private fun rows(uri: Uri): List<Map<String, String?>> =
        resolver.query(uri, null, null, null, null)!!.use { cursor ->
            generateSequence { if (cursor.moveToNext()) cursor else null }
                .map { row -> cursor.columnNames.associateWith { row.getString(row.getColumnIndexOrThrow(it)) } }
                .toList()
        }
}
