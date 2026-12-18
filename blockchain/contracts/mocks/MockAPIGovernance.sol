// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import {IAPIGovernance} from "../interfaces/IAPIGovernance.sol";

/// @notice Mock minimale di APIGovernance riservato ai test isolati del Registry (I-03.9).
/// @dev Non deve essere incluso nel deployment effettivo del sistema.
contract MockAPIGovernance is IAPIGovernance {
    address private _registryAddress;
    mapping(bytes32 => bool) private _apiExists;
    mapping(bytes32 => address) private _apiProviders;

    constructor(address initialRegistryAddress) {
        _registryAddress = initialRegistryAddress;
    }

    function setRegistryAddress(address newRegistryAddress) external {
        _registryAddress = newRegistryAddress;
    }

    function setApi(bytes32 apiId, address provider) external {
        _apiExists[apiId] = true;
        _apiProviders[apiId] = provider;
    }

    function removeApi(bytes32 apiId) external {
        delete _apiExists[apiId];
        delete _apiProviders[apiId];
    }

    function getRegistryAddress() external view override returns (address) {
        return _registryAddress;
    }

    function apiExists(bytes32 apiId) external view override returns (bool) {
        return _apiExists[apiId];
    }

    function getApiProvider(bytes32 apiId) external view override returns (address) {
        return _apiProviders[apiId];
    }
}

/// @notice Contratto vuoto privo di getRegistryAddress() per il test T-11.
contract MockNoGetter {}

/// @notice Contratto che restituisce byte grezzi arbitrari su staticcall per il test T-13.
contract MockInvalidReturnGovernance {
    bytes private _rawReturnData;

    function setRawReturnData(bytes calldata data) external {
        _rawReturnData = data;
    }

    fallback() external {
        bytes memory data = _rawReturnData;
        assembly {
            return(add(data, 0x20), mload(data))
        }
    }
}