/**
 * Helpers that translate backend technical identifiers, status strings, and system messages
 * into clear, non-technical language for accounts clerks while leaving backend logic untouched.
 */

export function formatDocumentType(docType: string | null | undefined): string {
  switch (docType) {
    case 'text_pdf':
      return 'Digital PDF';
    case 'scanned_pdf':
      return 'Scanned PDF';
    case 'image':
      return 'Scanned Image';
    default:
      return docType || 'Unknown';
  }
}

export function formatTextReaderMethod(method: string | null | undefined): string {
  switch (method) {
    case 'pymupdf_text':
      return 'Direct PDF Text';
    case 'windows_ocr_fallback':
      return 'Windows Text Recognition';
    case 'tesseract_ocr':
      return 'Standard Text Reader';
    case 'mixed':
      return 'Digital PDF + Text Recognition';
    case 'unavailable':
      return 'Unavailable';
    default:
      return method || 'Unknown';
  }
}

export function formatExtractionMethodLabel(
  method: string | null | undefined,
  aiProvider?: string | null,
): string {
  if (!method) return 'Not Processed';
  if (method === 'fallback_rule_based') return 'Automatic Backup Extraction';
  const provider = (aiProvider || method.replace('llm_', '')).toUpperCase();
  return `AI Invoice Reader (${provider})`;
}

export function formatCheckTitle(ruleId: string, fallbackName: string): string {
  switch (ruleId) {
    case 'required_fields':
      return 'Required Information Check';
    case 'date_logic':
      return 'Invoice & Due Date Check';
    case 'line_item_arithmetic':
      return 'Line-Item Calculation Check';
    case 'subtotal_check':
      return 'Subtotal Calculation Check';
    case 'tax_calculation':
      return 'Tax Calculation Check';
    case 'grand_total_check':
      return 'Grand Total Calculation Check';
    case 'currency_consistency':
      return 'Currency Check';
    case 'readability_and_completeness':
      return 'Document Quality & Missing Information';
    default:
      return fallbackName;
  }
}

export function formatCheckMessage(message: string): string {
  if (message.includes('Structured extraction failed schema validation')) {
    return 'The system could not reliably read the invoice format. Please check and enter any missing details manually.';
  }
  return message
    .replace('Missing optional/supporting fields:', 'Missing supporting details:')
    .replace(/is not a valid YYYY-MM-DD date\./g, 'is not a valid date (expected YYYY-MM-DD).')
    .replace(/All required invoice fields \([^)]+\) are present\./, 'All required invoice details are present.');
}

export function formatOcrWarning(warning: string): string {
  const lower = warning.toLowerCase();
  if (lower.includes('windows media ocr fallback')) {
    return 'The system used Windows text recognition to read this scanned invoice. Please compare the extracted details with the original document.';
  }
  if (lower.includes('low image contrast')) {
    return 'The scan appears faded or low contrast. Please verify the numbers and text against the original document.';
  }
  if (lower.includes('low image resolution')) {
    return 'The image resolution is low. Please verify the extracted details carefully against the original document.';
  }
  if (lower.includes('very little readable text')) {
    return 'Very little readable text could be found in this document.';
  }
  if (lower.includes('excessive symbols or garbled')) {
    return 'Some scanned text looks unclear; the document may be blurry or tilted.';
  }
  if (lower.includes('low tesseract ocr confidence')) {
    return 'Text reading quality was low for this scan. Manual review is required.';
  }
  if (lower.includes('no ocr fallback is available')) {
    return 'No document text reader is available on this system to read scanned pages.';
  }
  return warning;
}

export function formatExtractionNote(note: string): string | null {
  const lower = note.toLowerCase();
  // Hide internal model-switching notice from main clerk view (still visible in Technical Details)
  if (lower.includes('configured model') && lower.includes('was unavailable for this api key')) {
    return null;
  }
  if (lower.includes('was unavailable') && lower.includes('rule-based fallback')) {
    return 'AI Service Unavailable: Automatic backup extraction was used instead. Please check the extracted details.';
  }
  if (lower.includes('no ai llm api key is configured')) {
    return 'Automatic backup extraction was used because AI Invoice Reader is not configured.';
  }
  if (lower.includes('confidence scores are not available for rule-based extraction')) {
    return 'Accuracy scores are not available for automatic backup extraction.';
  }
  if (lower.includes('failed pydantic schema validation')) {
    return 'AI-based invoice data extraction did not pass the data format check. Please review and enter details manually.';
  }
  if (lower.includes('no readable document text')) {
    return 'No readable text could be found in this document.';
  }
  return note;
}

export function formatReviewReason(reason: string): string {
  const lower = reason.toLowerCase();
  if (lower.includes('document processing failed')) {
    return 'The system could not finish reading this document.';
  }
  if (lower.includes('failed structured schema validation')) {
    return 'The extracted information did not pass the data format check. Please review all fields manually.';
  }
  if (lower.includes('no ocr engine was available')) {
    return 'The document text reader could not read this scanned file.';
  }
  if (lower.includes('ocr text quality or scan clarity')) {
    return 'The scanned document may be blurry or unclear. Please verify the extracted details carefully.';
  }
  if (lower.includes('low ocr confidence')) {
    return reason.replace(/Low OCR confidence/i, 'Low text reading quality');
  }
  if (lower.includes('rule-based fallback')) {
    return 'Extracted using Automatic Backup Extraction instead of AI; please verify the details.';
  }
  if (lower.includes('validation detected')) {
    return reason
      .replace(/^Validation detected/i, 'Invoice checks found')
      .replace(/missing required fields or mismatched totals/i, 'missing required details or calculation mismatches');
  }
  if (lower.includes('validation raised')) {
    return reason.replace(/^Validation raised/i, 'Invoice checks raised');
  }
  if (lower.includes('exact duplicate detected')) {
    return reason.replace(/Exact duplicate detected/i, 'Exact duplicate invoice found');
  }
  if (lower.includes('possible duplicate detected')) {
    return reason.replace(/Possible duplicate detected/i, 'Possible duplicate invoice found');
  }
  if (lower.includes('awaiting mandatory human accounts review')) {
    return 'Manual review required before payment approval.';
  }
  return reason;
}

export function formatReviewerLabel(name: string): string {
  return name === 'Automated Pipeline' ? 'Processing History' : name;
}

export function formatHistoryActionLabel(action: string): string {
  switch (action) {
    case 'system_processed':
      return 'Invoice processed';
    case 'system_failed':
      return 'Processing failed';
    case 'save_corrections':
      return 'Corrections saved';
    case 'mark_reviewed':
      return 'Marked as reviewed';
    case 'mark_ready_for_approval':
      return 'Marked awaiting approval';
    case 'flag_for_review':
      return 'Flagged for review';
    default:
      return action.replace(/_/g, ' ');
  }
}

export function formatHistoryNotes(action: string, notes: string | null): string | null {
  if (!notes) return null;
  if (action === 'system_processed' && notes.startsWith('Processed via ')) {
    const usedBackup = notes.includes('fallback_rule_based');
    const usedOcr = notes.includes('windows_ocr_fallback') || notes.includes('tesseract_ocr');
    const parts: string[] = [
      usedBackup ? 'Processed using Automatic Backup Extraction.' : 'Processed using AI Invoice Reader.',
    ];
    if (usedOcr) {
      parts.push('Document text was read using scanned text recognition.');
    }
    if (notes.includes('Awaiting mandatory human accounts review')) {
      parts.push('Manual review required before payment approval.');
    }
    return parts.join(' ');
  }
  return notes;
}
