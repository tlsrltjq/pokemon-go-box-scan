package app.boxscan.phone

import android.content.Context
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.DocumentsContract.Root
import android.provider.DocumentsProvider
import app.boxscan.core.ScanFile
import java.io.File
import java.io.FileNotFoundException

/**
 * Shows the saved scans to the phone's file picker as "박스 스캔", so that the browser can upload one to the computer,
 * and lets the share sheet hand one to another app. Reading only: nothing can be put into the app this way.
 *
 * Only the system's file picker may list the files (the permission in the manifest). An app gets one file when the
 * user picks or shares it.
 */
class ScanFiles : DocumentsProvider() {
    override fun onCreate() = true

    override fun queryRoots(projection: Array<String>?): Cursor {
        val cursor = MatrixCursor(projection ?: ROOT_COLUMNS)
        cursor.newRow().apply {
            add(Root.COLUMN_ROOT_ID, ROOT)
            add(Root.COLUMN_DOCUMENT_ID, ROOT)
            add(Root.COLUMN_TITLE, "박스 스캔")
            add(Root.COLUMN_ICON, R.mipmap.ic_launcher)
            add(Root.COLUMN_FLAGS, Root.FLAG_LOCAL_ONLY or Root.FLAG_SUPPORTS_RECENTS)
            add(Root.COLUMN_MIME_TYPES, MIME)
        }
        return cursor
    }

    override fun queryDocument(documentId: String, projection: Array<String>?): Cursor {
        val cursor = MatrixCursor(projection ?: DOCUMENT_COLUMNS)
        if (documentId == ROOT) {
            cursor.newRow().apply {
                add(Document.COLUMN_DOCUMENT_ID, ROOT)
                add(Document.COLUMN_DISPLAY_NAME, "박스 스캔")
                add(Document.COLUMN_MIME_TYPE, Document.MIME_TYPE_DIR)
                add(Document.COLUMN_FLAGS, Document.FLAG_DIR_PREFERS_LAST_MODIFIED)  // the newest scan first
            }
        } else {
            row(cursor, file(documentId))
        }
        return cursor
    }

    override fun queryChildDocuments(parentDocumentId: String, projection: Array<String>?, sortOrder: String?): Cursor {
        if (parentDocumentId != ROOT) throw FileNotFoundException(parentDocumentId)
        val context = context ?: throw FileNotFoundException(parentDocumentId)
        val cursor = MatrixCursor(projection ?: DOCUMENT_COLUMNS)
        for (file in newest(context)) row(cursor, file)
        cursor.setNotificationUri(context.contentResolver, DocumentsContract.buildChildDocumentsUri(AUTHORITY, ROOT))
        return cursor
    }

    /** The scans are among the files that the picker shows as it opens, before its menu is used. */
    override fun queryRecentDocuments(rootId: String, projection: Array<String>?): Cursor {
        val context = context ?: throw FileNotFoundException(rootId)
        val cursor = MatrixCursor(projection ?: DOCUMENT_COLUMNS)
        for (file in newest(context).take(RECENT)) row(cursor, file)
        cursor.setNotificationUri(context.contentResolver, DocumentsContract.buildRecentDocumentsUri(AUTHORITY, ROOT))
        return cursor
    }

    private fun newest(context: Context): List<File> =
        (folder(context).listFiles { file -> file.isFile && file.name.endsWith(ScanFile.SUFFIX) } ?: emptyArray())
            .sortedByDescending { it.lastModified() }

    override fun openDocument(documentId: String, mode: String, signal: CancellationSignal?): ParcelFileDescriptor {
        if (mode != "r") throw UnsupportedOperationException("읽기만 됩니다")
        return ParcelFileDescriptor.open(file(documentId), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun isChildDocument(parentDocumentId: String, documentId: String) = parentDocumentId == ROOT

    private fun row(cursor: MatrixCursor, file: File) {
        cursor.newRow().apply {
            add(Document.COLUMN_DOCUMENT_ID, file.name)
            add(Document.COLUMN_DISPLAY_NAME, title(file.name))
            add(Document.COLUMN_MIME_TYPE, MIME)
            add(Document.COLUMN_SIZE, file.length())
            add(Document.COLUMN_LAST_MODIFIED, file.lastModified())
            add(Document.COLUMN_FLAGS, 0)
        }
    }

    /** A document's name is a file's name in the one folder, and nothing that leads out of it. */
    private fun file(documentId: String): File {
        val context = context ?: throw FileNotFoundException(documentId)
        val file = File(folder(context), documentId)
        val plain = documentId == file.name && documentId.endsWith(ScanFile.SUFFIX) && !documentId.startsWith(".")
        if (!plain || !file.isFile) throw FileNotFoundException(documentId)
        return file
    }

    companion object {
        const val AUTHORITY = "app.boxscan.phone.files"

        /** A scan file has no kind of its own that a phone knows. */
        const val MIME = "application/octet-stream"
        private const val ROOT = "scans"
        private const val RECENT = 10
        private val STAMP = Regex("""\d{4}-(\d\d)-(\d\d) (\d\d)(\d\d)\d\d""")
        private val ROOT_COLUMNS = arrayOf(
            Root.COLUMN_ROOT_ID, Root.COLUMN_DOCUMENT_ID, Root.COLUMN_TITLE, Root.COLUMN_ICON, Root.COLUMN_FLAGS,
            Root.COLUMN_MIME_TYPES,
        )
        private val DOCUMENT_COLUMNS = arrayOf(
            Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE,
            Document.COLUMN_LAST_MODIFIED, Document.COLUMN_FLAGS,
        )

        /** The finished scans. */
        fun folder(context: Context) = File(context.filesDir, "scans")

        /** A scan that is running, as a folder of its parts. */
        fun working(context: Context) = File(context.filesDir, "working")

        /**
         * A scan's name outside the app. The file picker shows some 14 letters of it, so the time comes first:
         * "12월 28일 13시 05분 박스 스캔.boxscan" for "박스 스캔 2026-12-28 130501.boxscan".
         */
        fun title(name: String): String {
            val (month, day, hour, minute) = STAMP.find(name)?.destructured ?: return name
            return "${month.toInt()}월 ${day.toInt()}일 ${hour.toInt()}시 ${minute}분 박스 스캔${ScanFile.SUFFIX}"
        }

        fun uri(file: File): Uri = DocumentsContract.buildDocumentUri(AUTHORITY, file.name)

        /** Tells an open file picker that a scan was saved or removed. */
        fun changed(context: Context) {
            val places = listOf(
                DocumentsContract.buildChildDocumentsUri(AUTHORITY, ROOT),
                DocumentsContract.buildRecentDocumentsUri(AUTHORITY, ROOT),
            )
            places.forEach { context.contentResolver.notifyChange(it, null) }
        }
    }
}
