// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {EnumerableSet} from "@openzeppelin/contracts/utils/structs/EnumerableSet.sol";
import {IAPIGovernance} from "./interfaces/IAPIGovernance.sol";
import {IConsumerDependencyRegistry} from "./interfaces/IConsumerDependencyRegistry.sol";

contract ConsumerDependencyRegistry is IConsumerDependencyRegistry, AccessControl {
    using EnumerableSet for EnumerableSet.AddressSet;

    address private _governanceAddress;
    mapping(bytes32 => EnumerableSet.AddressSet) private _consumersByApi;

    event GovernanceBound(address indexed governance);
    event ConsumerRegistered(bytes32 indexed apiId, address indexed consumer);
    event ConsumerRemoved(bytes32 indexed apiId, address indexed consumer);

    error ZeroAddress();
    error AlreadyBound();
    error InvalidBinding();
    error NotBound();
    error ApiNotFound(bytes32 apiId);
    error ProviderAsConsumer();
    error DuplicateConsumer();
    error DependencyNotFound();

    constructor(address admin) {
        if (admin == address(0)) {
            revert ZeroAddress();
        }
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    function bindGovernance(address governanceAddress) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (_governanceAddress != address(0)) {
            revert AlreadyBound();
        }
        if (governanceAddress == address(0)) {
            revert ZeroAddress();
        }
        if (governanceAddress.code.length == 0) {
            revert InvalidBinding();
        }

        (bool success, bytes memory returnData) = governanceAddress.staticcall(
            abi.encodeCall(IAPIGovernance.getRegistryAddress, ())
        );
        if (!success || returnData.length != 32) {
            revert InvalidBinding();
        }

        uint256 word = abi.decode(returnData, (uint256));
        if (word >> 160 != 0 || address(uint160(word)) != address(this)) {
            revert InvalidBinding();
        }

        _governanceAddress = governanceAddress;
        emit GovernanceBound(governanceAddress);
    }

    function getGovernanceAddress() external view override returns (address) {
        return _governanceAddress;
    }

    function registerConsumer(bytes32 apiId, address consumer) external onlyRole(DEFAULT_ADMIN_ROLE) {
        address governance = _requireBoundAndApiExists(apiId);
        if (consumer == address(0)) {
            revert ZeroAddress();
        }
        if (consumer == IAPIGovernance(governance).getApiProvider(apiId)) {
            revert ProviderAsConsumer();
        }
        if (!_consumersByApi[apiId].add(consumer)) {
            revert DuplicateConsumer();
        }
        emit ConsumerRegistered(apiId, consumer);
    }

    function removeConsumer(bytes32 apiId, address consumer) external onlyRole(DEFAULT_ADMIN_ROLE) {
        _requireBoundAndApiExists(apiId);
        if (!_consumersByApi[apiId].remove(consumer)) {
            revert DependencyNotFound();
        }
        emit ConsumerRemoved(apiId, consumer);
    }

    function isConsumer(bytes32 apiId, address consumer) external view returns (bool) {
        return _consumersByApi[apiId].contains(consumer);
    }

    function getConsumers(bytes32 apiId) external view override returns (address[] memory) {
        _requireBoundAndApiExists(apiId);
        return _consumersByApi[apiId].values();
    }

    function getConsumerCount(bytes32 apiId) external view returns (uint256) {
        _requireBoundAndApiExists(apiId);
        return _consumersByApi[apiId].length();
    }

    function _requireBoundAndApiExists(bytes32 apiId) private view returns (address governance) {
        governance = _governanceAddress;
        if (governance == address(0)) {
            revert NotBound();
        }
        if (!IAPIGovernance(governance).apiExists(apiId)) {
            revert ApiNotFound(apiId);
        }
    }
}