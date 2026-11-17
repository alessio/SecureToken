// UNBUILT. Platform layer for the iOS authenticator app. Not compiled: Xcode was not available.
// The secret is stored in the Keychain with an access control that requires a biometric match,
// bound to the current enrolled biometrics (biometryCurrentSet). A new enrolment invalidates the item.
import Foundation
import LocalAuthentication
import Security

enum KeyVaultError: Error {
    case notFound
    case userCancelled
    case biometricFailed
    case keychain(OSStatus)
}

final class KeyVault {
    private let service = "com.twofa.authenticator.device"

    /// Stores the secret. ThisDeviceOnly keeps it out of iCloud Keychain sync and device-to-device backups.
    func store(secret: Data, account: String) throws {
        var error: Unmanaged<CFError>?
        guard let access = SecAccessControlCreateWithFlags(
            nil,
            kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly,
            .biometryCurrentSet,
            &error
        ) else {
            throw KeyVaultError.keychain(errSecParam)
        }
        let base: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(base as CFDictionary)
        var add = base
        add[kSecValueData as String] = secret
        add[kSecAttrAccessControl as String] = access
        let status = SecItemAdd(add as CFDictionary, nil)
        guard status == errSecSuccess else { throw KeyVaultError.keychain(status) }
    }

    /// Reads the secret. The system shows the biometric prompt with `reason`. Throws if the match fails,
    /// or if biometrics were re-enrolled since the item was stored.
    func load(account: String, reason: String) throws -> Data {
        let context = LAContext()
        context.localizedReason = reason
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecUseAuthenticationContext as String: context,
        ]
        var out: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &out)
        switch status {
        case errSecSuccess:
            guard let data = out as? Data else { throw KeyVaultError.keychain(errSecDecode) }
            return data
        case errSecItemNotFound:
            throw KeyVaultError.notFound
        case errSecUserCanceled:
            throw KeyVaultError.userCancelled
        case errSecAuthFailed:
            throw KeyVaultError.biometricFailed
        default:
            throw KeyVaultError.keychain(status)
        }
    }

    func delete(account: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
    }
}
