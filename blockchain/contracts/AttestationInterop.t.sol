pragma solidity ^0.8.28;
import {Test} from "forge-std/Test.sol";
import {EIP712} from "@openzeppelin/contracts/utils/cryptography/EIP712.sol";
import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";


contract AttestationVerificationHarness is EIP712 {

    struct Attestation {
        bytes32 apiId;
        address provider;
        uint256 baselineVersion;
        bytes32 baselineHash;
        uint256 candidateVersion;
        bytes32 openApiHash;
        bytes32 reportHash;
        bool hasBreaking;
        bytes32 strategyId;
        uint256 policyVersion;
        bytes32 nonce;
        uint256 expiresAt;
    }

    bytes32 public constant ATTESTATION_TYPEHASH = keccak256(
        "Attestation(bytes32 apiId,address provider,uint256 baselineVersion,bytes32 baselineHash,uint256 candidateVersion,bytes32 openApiHash,bytes32 reportHash,bool hasBreaking,bytes32 strategyId,uint256 policyVersion,bytes32 nonce,uint256 expiresAt)"
    );

    constructor(
        string memory name,
        string memory version
    ) EIP712(name, version) {}

    function domainSeparator() external view returns (bytes32) {
        return _domainSeparatorV4();
    }

    function structHash(
        Attestation memory attestation
    ) public pure returns (bytes32) {

        return keccak256(
            abi.encode(
                ATTESTATION_TYPEHASH,
                attestation
            )
        );
    }

    function digest(
        Attestation memory attestation
    ) public view returns (bytes32) {

        return _hashTypedDataV4(
            structHash(attestation)
        );
    }

    function recover(
        Attestation memory attestation,
        bytes memory signature
    ) external view returns (address) {

        return ECDSA.recover(
            digest(attestation),
            signature
        );
    }
}


contract AttestationInteropTest is Test {

    AttestationVerificationHarness private harness;

    AttestationVerificationHarness.Attestation private original;

    bytes private signature;

    address private expectedSigner;
    address private verifyingContract;

    bytes32 private expectedTypeHash;
    bytes32 private expectedDomainTypeHash;
    bytes32 private expectedStructHash;
    bytes32 private expectedDomainSeparator;
    bytes32 private expectedDigest;

    uint256 private chainId;

    uint256 private constant SECP256K1_N =
        0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141;


    function setUp() public {

        string memory path = string.concat(
            vm.projectRoot(),
            "/../test-vectors/attestation_eip712.json"
        );

        string memory json = vm.readFile(path);

        chainId = vm.parseJsonUint(
            json,
            ".domain.chainId"
        );

        verifyingContract = vm.parseJsonAddress(
            json,
            ".domain.verifyingContract"
        );

        expectedSigner = vm.parseJsonAddress(
            json,
            ".signer"
        );

        expectedTypeHash = vm.parseJsonBytes32(
            json,
            ".typeHash"
        );

        expectedDomainTypeHash = vm.parseJsonBytes32(
            json,
            ".domainTypeHash"
        );

        expectedStructHash = vm.parseJsonBytes32(
            json,
            ".structHash"
        );

        expectedDomainSeparator = vm.parseJsonBytes32(
            json,
            ".domainSeparator"
        );

        expectedDigest = vm.parseJsonBytes32(
            json,
            ".digest"
        );

        signature = vm.parseJsonBytes(
            json,
            ".signature"
        );

        original.apiId = vm.parseJsonBytes32(
            json, ".message.apiId"
        );

        original.provider = vm.parseJsonAddress(
            json, ".message.provider"
        );

        original.baselineVersion = vm.parseJsonUint(
            json, ".message.baselineVersion"
        );

        original.baselineHash = vm.parseJsonBytes32(
            json, ".message.baselineHash"
        );

        original.candidateVersion = vm.parseJsonUint(
            json, ".message.candidateVersion"
        );

        original.openApiHash = vm.parseJsonBytes32(
            json, ".message.openApiHash"
        );

        original.reportHash = vm.parseJsonBytes32(
            json, ".message.reportHash"
        );

        original.hasBreaking = vm.parseJsonBool(
            json, ".message.hasBreaking"
        );

        original.strategyId = vm.parseJsonBytes32(
            json, ".message.strategyId"
        );

        original.policyVersion = vm.parseJsonUint(
            json, ".message.policyVersion"
        );

        original.nonce = vm.parseJsonBytes32(
            json, ".message.nonce"
        );

        original.expiresAt = vm.parseJsonUint(
            json, ".message.expiresAt"
        );

        vm.chainId(chainId);

        AttestationVerificationHarness deployed =
            new AttestationVerificationHarness(
                "ContractChain",
                "1"
            );

        // Install the test runtime at the fixed address
        // used by the shared Golden Test Vector.
        vm.etch(
            verifyingContract,
            address(deployed).code
        );

        harness = AttestationVerificationHarness(
            verifyingContract
        );
    }


    function test_TypeHash() public view {

        assertEq(
            harness.ATTESTATION_TYPEHASH(),
            expectedTypeHash
        );
    }


    function test_DomainTypeHash() public view {

        bytes32 actual = keccak256(
            "EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
        );

        assertEq(actual, expectedDomainTypeHash);
    }


    function test_StructHash() public view {

        assertEq(
            harness.structHash(original),
            expectedStructHash
        );
    }


    function test_DomainSeparator() public view {

        assertEq(
            harness.domainSeparator(),
            expectedDomainSeparator
        );
    }


    function test_Digest() public view {

        assertEq(
            harness.digest(original),
            expectedDigest
        );
    }


    function test_PythonSignatureRecovery() public view {

        assertEq(signature.length, 65);

        assertEq(
            harness.recover(original, signature),
            expectedSigner
        );
    }


    function test_AllFieldsAreSigned() public view {

        for (uint256 i = 0; i < 12; i++) {

            AttestationVerificationHarness.Attestation
                memory modified = original;

            if (i == 0) {
                modified.apiId = bytes32(uint256(99));
            } else if (i == 1) {
                modified.provider = address(0x1234);
            } else if (i == 2) {
                modified.baselineVersion += 1;
            } else if (i == 3) {
                modified.baselineHash = bytes32(uint256(99));
            } else if (i == 4) {
                modified.candidateVersion += 1;
            } else if (i == 5) {
                modified.openApiHash = bytes32(uint256(99));
            } else if (i == 6) {
                modified.reportHash = bytes32(uint256(99));
            } else if (i == 7) {
                modified.hasBreaking = !modified.hasBreaking;
            } else if (i == 8) {
                modified.strategyId = bytes32(uint256(99));
            } else if (i == 9) {
                modified.policyVersion += 1;
            } else if (i == 10) {
                modified.nonce = bytes32(uint256(99));
            } else if (i == 11) {
                modified.expiresAt += 1;
            }

            assertNotEq(
                harness.digest(modified),
                expectedDigest
            );

            assertNotEq(
                harness.recover(modified, signature),
                expectedSigner
            );
        }
    }


    function test_ChainIdSeparation() public {

        vm.chainId(chainId + 1);

        assertNotEq(
            harness.digest(original),
            expectedDigest
        );

        assertNotEq(
            harness.recover(original, signature),
            expectedSigner
        );
    }


    function test_ContractAddressSeparation() public {

        AttestationVerificationHarness other =
            new AttestationVerificationHarness(
                "ContractChain",
                "1"
            );

        assertNotEq(
            other.digest(original),
            expectedDigest
        );

        assertNotEq(
            other.recover(original, signature),
            expectedSigner
        );
    }


    function test_DomainNameSeparation() public {

        AttestationVerificationHarness other =
            new AttestationVerificationHarness(
                "OtherProtocol",
                "1"
            );

        vm.etch(
            verifyingContract,
            address(other).code
        );

        assertNotEq(
            harness.digest(original),
            expectedDigest
        );

        assertNotEq(
            harness.recover(original, signature),
            expectedSigner
        );
    }


    function test_DomainVersionSeparation() public {

        AttestationVerificationHarness other =
            new AttestationVerificationHarness(
                "ContractChain",
                "2"
            );

        vm.etch(
            verifyingContract,
            address(other).code
        );

        assertNotEq(
            harness.digest(original),
            expectedDigest
        );

        assertNotEq(
            harness.recover(original, signature),
            expectedSigner
        );
    }


    function test_InvalidSignatureLength() public {

        bytes memory invalid = new bytes(64);

        vm.expectRevert();

        harness.recover(original, invalid);
    }


    function test_InvalidRecoveryIdentifier() public {

        bytes memory invalid = signature;

        invalid[64] = bytes1(uint8(0));

        vm.expectRevert();

        harness.recover(original, invalid);
    }


    function test_HighSSignatureRejected() public {

        bytes memory malformedSignature = signature;

        uint256 s;

        assembly {
            s := mload(add(malformedSignature, 64))
        }

        uint256 highS = SECP256K1_N - s;

        assembly {
            mstore(add(malformedSignature, 64), highS)
        }

        malformedSignature[64] =
            malformedSignature[64] == bytes1(uint8(27))
                ? bytes1(uint8(28))
                : bytes1(uint8(27));

        vm.expectRevert();

        harness.recover(original, malformedSignature);
    }
}
