/*
 *  Open Fodder
 *  ---------------
 *
 *  Copyright (C) 2008-2026 Open Fodder
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License along
 *  with this program; if not, write to the Free Software Foundation, Inc.,
 *  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
 *
 */

#include "stdafx.hpp"
#include "Platform/Amiga/dernc.hpp"

cResources::cResources(const sGameVersion& pVersion) : mVersion(pVersion) {
}

tSharedBuffer cResources::fileGet(const std::string& pFilename) const {
	return ReadLooseFile(pFilename);
}

std::shared_ptr<cMapData> cResources::LoadCampaignPhase(const cCampaign& pCampaign, const std::string& pBasename) const {
	const auto game = pCampaign.GetRetailGame();
	if (game == mVersion.mGame)
		return LoadRetailPhase(pCampaign, pBasename);
	return LoadOriginalPhase(pCampaign, pBasename, game == eGame::CF2);
}

std::shared_ptr<cMapData> cResources::LoadRetailPhase(const cCampaign& pCampaign, const std::string& pBasename) const {
	return LoadOriginalPhase(pCampaign, pBasename, mVersion.isCannonFodder2());
}

std::shared_ptr<cMapData> cResources::LoadOriginalPhase(const cCampaign& pCampaign, const std::string& pBasename, bool pCF2) const {
	const auto read = [&](const char* pExtension) {
		const auto filename = pBasename + pExtension;
		const auto path = pCampaign.GetPathToFile(filename);
		return g_ResourceMan->FileExists(path) ? g_ResourceMan->FileRead(path) : fileGet(filename);
	};
	return std::make_shared<cOriginalMap>(read(".map"), read(".spt"), pCF2);
}

tSharedBuffer cResources::FindPackFile(const std::string& pFilename) const {
	auto file = ReadLooseFile(pFilename);
	return file->empty() ? nullptr : file;
}

tSharedBuffer cResources::ReadLooseFile(const std::string& pFilename) const {
	return ReadFile(mVersion.getDataFilePath(pFilename));
}

tSharedBuffer cResources::ReadFile(const std::string& pPath) {
	constexpr uint32 RNCHeaderSize = 18;
	constexpr uint32 MaxUnpackedSize = 64 * 1024 * 1024;
	auto file = g_ResourceMan->FileRead(pPath);
	if (file->size() < 4 || std::memcmp(file->data(), "RNC\x01", 4) != 0)
		return file;

	if (file->size() < RNCHeaderSize)
		return std::make_shared<std::vector<uint8>>();

	const auto size = readBEDWord(file->data() + 4);
	const auto packedSize = readBEDWord(file->data() + 8);
	if (!size || size > MaxUnpackedSize || packedSize > file->size() - RNCHeaderSize)
		return std::make_shared<std::vector<uint8>>();

	auto unpacked = std::make_shared<std::vector<uint8>>(size);
	if (rnc_unpack_checked(file->data(), file->size(), unpacked->data(), unpacked->size()) != static_cast<long>(size))
		unpacked->clear();
	return unpacked;
}

size_t cResources::fileLoadTo( const std::string& pFilename, uint8* pTarget ) {

	auto File = fileGet( pFilename );

	if (File->size()) {
		std::memcpy( pTarget, File->data(), File->size() );
		return File->size();
	}

	return false;
}
