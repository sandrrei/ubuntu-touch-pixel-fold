// felix-shared-secret: perform the KeyMint/TEE shared-secret (auth-token HMAC)
// agreement that keystore2 normally runs at boot. Halium strips keystore2, so
// the agreement never happens and the TEE auth-token key stays uninitialised
// (4 bytes). Then any auth-token-bound TEE op fails, e.g. the FPC fingerprint
// HAL: "keymaster_get_auth_token_key: auth token key wrong length: 4, expected
// 32" / "fp get hmac key has failed with code: -32".
//
// This runs once, after the keymint HALs are up, inside the Halium `android`
// container. It asks each ISharedSecret instance for its parameters, then calls
// computeSharedSecret on every instance with the SAME ordered list, which makes
// the TEE derive the shared 32-byte auth-token HMAC key. The instances return a
// "sharing check" that must match across all of them.

#include <aidl/android/hardware/security/sharedsecret/ISharedSecret.h>
#include <aidl/android/hardware/security/sharedsecret/SharedSecretParameters.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

#include <cstdio>
#include <memory>
#include <string>
#include <vector>

using aidl::android::hardware::security::sharedsecret::ISharedSecret;
using aidl::android::hardware::security::sharedsecret::SharedSecretParameters;
using ndk::SpAIBinder;

// The instances that participate, in the order keystore2 uses.
static const char* kInstances[] = {"default", "strongbox"};

static std::shared_ptr<ISharedSecret> getInstance(const std::string& name) {
    const std::string fq = std::string(ISharedSecret::descriptor) + "/" + name;
    if (!AServiceManager_isDeclared(fq.c_str())) {
        fprintf(stderr, "felix-shared-secret: %s not declared\n", fq.c_str());
        return nullptr;
    }
    SpAIBinder bin(AServiceManager_waitForService(fq.c_str()));
    return ISharedSecret::fromBinder(bin);
}

int main() {
    ABinderProcess_startThreadPool();

    std::vector<std::shared_ptr<ISharedSecret>> svcs;
    std::vector<SharedSecretParameters> params;

    for (const char* n : kInstances) {
        auto s = getInstance(n);
        if (!s) continue;
        SharedSecretParameters p;
        auto st = s->getSharedSecretParameters(&p);
        if (!st.isOk()) {
            fprintf(stderr, "felix-shared-secret: getSharedSecretParameters(%s) failed: %s\n",
                    n, st.getDescription().c_str());
            return 1;
        }
        fprintf(stderr, "felix-shared-secret: %s params: seed=%zu nonce=%zu\n",
                n, p.seed.size(), p.nonce.size());
        svcs.push_back(std::move(s));
        params.push_back(std::move(p));
    }

    if (svcs.empty()) {
        fprintf(stderr, "felix-shared-secret: no ISharedSecret instances found\n");
        return 1;
    }

    std::vector<uint8_t> firstCheck;
    for (size_t i = 0; i < svcs.size(); ++i) {
        std::vector<uint8_t> check;
        auto st = svcs[i]->computeSharedSecret(params, &check);
        if (!st.isOk()) {
            fprintf(stderr, "felix-shared-secret: computeSharedSecret[%s] failed: %s\n",
                    kInstances[i], st.getDescription().c_str());
            return 1;
        }
        if (i == 0) {
            firstCheck = check;
        } else if (check != firstCheck) {
            fprintf(stderr, "felix-shared-secret: sharing check mismatch on %s\n", kInstances[i]);
            return 1;
        }
    }

    fprintf(stderr, "felix-shared-secret: OK — shared secret agreed, auth-token key established "
                    "(sharing check %zu bytes)\n", firstCheck.size());
    return 0;
}
