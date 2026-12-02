"""RecallTech evidence-based counterfeit/scam risk *flags*, not authenticity certification.

No provider connections, no database writes, and no claims that IMEI checks verify identity.
Optional fields default to unknown: absence of evidence is never treated as proof of fraud.
"""
from __future__ import annotations
import re
from typing import Any
from deal_check_engine import clean_imei, imei_luhn_valid

CHOICES = {'yes', 'no', 'unknown'}


def evaluate_risks(*, imei=None, box_imei=None, device_imei=None,
                   serial_number=None, box_serial=None, device_serial=None,
                   operating_system='unknown', receipt_status='unknown',
                   seller_id_status='unknown', activation_lock='unknown',
                   matching_imei_count=0, matching_serial_count=0,
                   brand='', model='') -> dict[str, Any]:
    flags = []
    checks = []

    def flag(code, severity, message, action):
        flags.append({'code':code, 'severity':severity, 'message':message, 'action':action})

    def norm_serial(s):
        return re.sub(r'\s+', '', str(s or '')).upper()

    for label, value in [('Entered IMEI', imei), ('Box IMEI', box_imei), ('Device IMEI', device_imei)]:
        candidate = clean_imei(value)
        if candidate:
            if not imei_luhn_valid(candidate):
                flag('invalid_'+label.lower().replace(' ','_'), 'high',
                     f'{label} has an invalid 15-digit format or checksum.',
                     'Read the physical label again and confirm the digits.')
            else:
                checks.append(f'{label} has a valid checksum only (not proof of authenticity).')

    box = clean_imei(box_imei)
    device = clean_imei(device_imei)
    if box and device and imei_luhn_valid(box) and imei_luhn_valid(device) and box != device:
        flag('box_device_imei_mismatch', 'high',
             'The IMEI on the box differs from the IMEI reported by the phone.',
             'Do not purchase until the discrepancy has been independently explained.')

    bs, ds = norm_serial(box_serial), norm_serial(device_serial)
    if bs and ds and bs != ds:
        flag('box_device_serial_mismatch', 'high',
             'The serial number on the box differs from the serial shown by the device.',
             'Check the physical box and device settings before proceeding.')

    if matching_imei_count:
        flag('duplicate_inventory_imei','high',
             'The entered IMEI is already recorded in this business mode.',
             'Investigate whether this is existing inventory, a resale or a duplicate entry.')
    if matching_serial_count:
        flag('duplicate_inventory_serial','high',
             'The entered serial number is already recorded in this business mode.',
             'Investigate this existing identifier before adding or buying another unit.')

    apple_phone = brand.casefold().strip() == 'apple' and bool(re.search(r'\biphone\b', model, re.I))
    if apple_phone and operating_system == 'android':
        flag('iphone_reports_android','high',
             'An item represented as an iPhone is reported to be running Android.',
             'Inspect About/Settings and seek independent device verification.')
    elif apple_phone and operating_system == 'ios':
        checks.append('iOS was reported by the user; it has not been independently verified.')

    if receipt_status == 'suspicious':
        flag('receipt_discrepancy','medium',
             'The supplied receipt was reported as suspicious or inconsistent.',
             'Verify the receipt directly with its claimed seller; do not trust screenshots alone.')
    if seller_id_status == 'inconsistent':
        flag('seller_details_inconsistent','medium',
             'Seller identity or ownership information was reported as inconsistent.',
             'Ask for verifiable proof of ownership and transaction details.')
    if activation_lock == 'yes':
        flag('activation_lock_present','high',
             'Activation Lock was reported as enabled.',
             'Do not purchase until the prior owner removes the lock and the device can be activated.')

    checks_required = [
      'Compare identifiers with the actual phone, not only its packaging.',
      'Check Activation Lock, device function, ownership and any applicable blacklist using authorised sources.',
      'Verify receipts with the issuing seller; a valid IMEI checksum never proves authenticity.',
    ]
    if any(f['severity']=='high' for f in flags):
        status='high_risk_flags'
    elif flags:
        status='review_required'
    else:
        status='no_reported_flags'
    return {
       'status':status,
       'flags':flags,
       'checks':checks,
       'recommended_checks':checks_required,
       'authenticity_verified':False,
       'blacklist_checked':False,
       'receipt_authenticated':False,
       'notice':'Rule-based warning flags only. No external authenticity, blacklist or ownership verification was performed.',
    }
