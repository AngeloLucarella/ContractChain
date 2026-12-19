// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

interface IAPIGovernance {
    function getRegistryAddress() external view returns (address);

    function apiExists(bytes32 apiId) external view returns (bool);

    function getApiProvider(bytes32 apiId) external view returns (address);
}