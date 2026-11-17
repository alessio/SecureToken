// UNBUILT. Platform layer for the Android authenticator app. Not compiled: the Android SDK was not
// available. Requires androidx.biometric:biometric (1.1.0 or later) and a FragmentActivity.
package com.twofa.authenticator.platform

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.spec.GCMParameterSpec

/**
 * Wraps the device secret with an AES-256-GCM key in the Android Keystore. Every use of that key
 * requires a fresh strong-biometric match, enforced by the Keystore and the BiometricPrompt CryptoObject.
 * The Keystore key cannot be exported, and it is invalidated when a new biometric is enrolled.
 */
class KeyVault(private val appFiles: File, private val alias: String = "twofa.device.wrap") {

    private val keyStore: KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    /** Creates the wrapping key once. Requires the Keystore, minSdk 28 or later. */
    fun ensureWrappingKey() {
        if (keyStore.containsAlias(alias)) return
        val builder = KeyGenParameterSpec.Builder(
            alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
        applyPerUseAuth(builder)
        KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(builder.build())
            generateKey()
        }
    }

    @Suppress("DEPRECATION")
    private fun applyPerUseAuth(builder: KeyGenParameterSpec.Builder) {
        // Per-use authentication: a timeout of 0 on API 30+ means every use needs a fresh match.
        // On API 28 and 29 the -1 duration plus a BiometricPrompt CryptoObject gives the same effect.
        if (Build.VERSION.SDK_INT >= 30) {
            builder.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
        } else {
            builder.setUserAuthenticationValidityDurationSeconds(-1)
        }
    }

    /** Cipher for encrypting a new secret. Must be passed through [authenticate] before use. */
    fun encryptCipher(): Cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
        init(Cipher.ENCRYPT_MODE, key())
    }

    /** Cipher for decrypting the stored secret. Must be passed through [authenticate] before use. */
    fun decryptCipher(iv: ByteArray): Cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
        init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
    }

    private fun key() = keyStore.getKey(alias, null) as javax.crypto.SecretKey

    /**
     * Shows the biometric prompt bound to [cipher]. On success, [onCipher] receives the authorised
     * cipher. Nothing is decrypted until that point, so a failed or cancelled match yields no key material.
     */
    fun authenticate(
        activity: FragmentActivity,
        cipher: Cipher,
        title: String,
        onCipher: (Cipher) -> Unit,
        onFailure: (String) -> Unit
    ) {
        val callback = object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                val authorised = result.cryptoObject?.cipher
                if (authorised != null) onCipher(authorised) else onFailure("no authorised cipher")
            }
            override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                onFailure(errString.toString())
            }
        }
        val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), callback)
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle(title)
            .setAllowedAuthenticators(KeyProperties.AUTH_BIOMETRIC_STRONG)
            .setNegativeButtonText("Cancel")
            .build()
        prompt.authenticate(info, BiometricPrompt.CryptoObject(cipher))
    }

    /** Stores the secret: IV (12 bytes) followed by the GCM ciphertext, in app-private storage. */
    fun store(authorised: Cipher, secret: ByteArray) {
        val ciphertext = authorised.doFinal(secret)
        File(appFiles, "$alias.bin").writeBytes(authorised.iv + ciphertext)
    }

    /** Reads the stored IV and ciphertext. Call [decryptCipher] with the IV, then [authenticate]. */
    fun readStored(): Pair<ByteArray, ByteArray>? {
        val file = File(appFiles, "$alias.bin")
        if (!file.exists()) return null
        val bytes = file.readBytes()
        return Pair(bytes.copyOfRange(0, 12), bytes.copyOfRange(12, bytes.size))
    }

    /** Decrypts with an authorised cipher. The caller must clear the returned array after signing. */
    fun open(authorised: Cipher, ciphertext: ByteArray): ByteArray = authorised.doFinal(ciphertext)

    fun delete() {
        keyStore.deleteEntry(alias)
        File(appFiles, "$alias.bin").delete()
    }
}
