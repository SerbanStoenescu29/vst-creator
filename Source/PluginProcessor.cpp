#include "PluginProcessor.h"
#include "PluginEditor.h"

static juce::AudioProcessorValueTreeState::ParameterLayout createParameterLayout()
{
    return {
        std::make_unique<juce::AudioParameterFloat>(
            "delayTime",
            "Delay Time",
            juce::NormalisableRange<float>(1.0f, 5000.0f, 1.0f),
            500.0f,
            juce::AudioParameterFloatAttributes().withLabel("ms"))
    };
}

VstAiDemoAudioProcessor::VstAiDemoAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input",  juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

void VstAiDemoAudioProcessor::prepareToPlay(double sampleRate, int /*samplesPerBlock*/)
{
    currentSampleRate = sampleRate;

    // Maximum delay = 5000 ms
    const int maxDelaySamples = static_cast<int>(std::ceil(5000.0 / 1000.0 * sampleRate));
    delayBufferLength = maxDelaySamples + 1;

    const int numChannels = getTotalNumInputChannels();
    delayBuffer.setSize(numChannels, delayBufferLength);
    delayBuffer.clear();
    writePosition = 0;
}

void VstAiDemoAudioProcessor::releaseResources()
{
    delayBuffer.setSize(0, 0);
}

bool VstAiDemoAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input  = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void VstAiDemoAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                            juce::MidiBuffer& /*midiMessages*/)
{
    juce::ScopedNoDenormals noDenormals;

    const float delayTimeMs = apvts.getRawParameterValue("delayTime")->load();
    const int delaySamples  = static_cast<int>(delayTimeMs / 1000.0f * static_cast<float>(currentSampleRate));

    const int numChannels = buffer.getNumChannels();
    const int numSamples  = buffer.getNumSamples();

    for (int channel = 0; channel < numChannels; ++channel)
    {
        auto* channelData  = buffer.getWritePointer(channel);
        auto* delayData    = delayBuffer.getWritePointer(channel);

        for (int sample = 0; sample < numSamples; ++sample)
        {
            const float inputSample = channelData[sample];

            // Calculate read position (wrapping)
            int readPosition = writePosition - delaySamples;
            if (readPosition < 0)
                readPosition += delayBufferLength;

            const float delayedSample = delayData[readPosition];

            // Write input into delay buffer
            delayData[writePosition] = inputSample;

            // Output is the delayed signal (100% wet, no dry)
            channelData[sample] = delayedSample;

            if (++writePosition >= delayBufferLength)
                writePosition = 0;
        }
    }
}

juce::AudioProcessorEditor* VstAiDemoAudioProcessor::createEditor()
{
    return new VstAiDemoAudioProcessorEditor(*this);
}

void VstAiDemoAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    copyXmlToBinary(*xml, destData);
}

void VstAiDemoAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xml(getXmlFromBinary(data, sizeInBytes));
    if (xml != nullptr && xml->hasTagName(apvts.state.getType()))
        apvts.replaceState(juce::ValueTree::fromXml(*xml));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new VstAiDemoAudioProcessor();
}
