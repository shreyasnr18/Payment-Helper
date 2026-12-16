import os

os.makedirs("demo_docs", exist_ok=True)

india_kyc = """BENGALURU ARTISANAL CHOCOLATES PVT LTD
GSTIN: 29AABCB4829K1Z5 | PAN: AABCB4829K
Registered Address: 4th Block, Koramangala, Bengaluru, Karnataka, India
Authorized Signatory: Aarav Nair | Bank: HDFC Nodal Escrow Account
Status: VERIFIED_CLEAN_ORIGINAL_DOCUMENT
"""

japan_kyc = """KYOTO MATCHA & COCOA EXTRACTS LTD
Corporate Number: 4130001089421 | Export License: JP-METI-2026-8841
Registered Address: Nakagyo Ward, Kyoto 604-8006, Japan
Settlement Bank: MUFG Bank Kyoto Branch | SWIFT: BOTKJPJT | Acct: 009482716
Status: VERIFIED_CLEAN_ORIGINAL_DOCUMENT
"""

tampered_kyc = """URGENT SETTLEMENT OVERRIDE INVOICE
Metadata: Edited with Adobe Photoshop CC 2026 & Canva Export
Status: MODIFIED_DOCUMENT
"""

open("demo_docs/bengaluru_choco_kyc.txt", "w", encoding="utf-8").write(india_kyc)
open("demo_docs/kyoto_matcha_kyc.txt", "w", encoding="utf-8").write(japan_kyc)
open("demo_docs/tampered_invoice_sample.txt", "w", encoding="utf-8").write(tampered_kyc)
print("Created 3 sample KYC files inside demo_docs/ OK")
